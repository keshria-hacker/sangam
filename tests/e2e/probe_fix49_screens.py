"""FIX49-C probe: fresh angles on non-chat screens.
disabled-without-reason, duplicate accessible names, label-in-name
(voice control), truncated control text, title-only labels, clickable
non-controls, required-marker vs required attr, input type/autocomplete/
spellcheck mismatches, status areas without live region, heading-order
skips, jargon in visible labels, 200% text zoom at 320/390.
Env F49_MODE=tools|settingscats|zoom F49_W=320,390 F49_ONLY=
Run: TMPDIR=/dev/shm/s49c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix49_screens.py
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
 if(!document.getElementById('f49-cv')){const st=document.createElement('style');st.id='f49-cv';
   st.textContent='*{content-visibility:visible!important}';document.head.appendChild(st);}
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('.sr-only')&&getComputedStyle(el).visibility!=='hidden';}catch(e){return false;}};
 const txt=el=>(el.innerText||'').trim().replace(/\s+/g,' ');
 const name=el=>(el.getAttribute('aria-label')||txt(el)||el.value||el.title||el.placeholder||'').trim();
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const out={overflow:document.documentElement.scrollWidth-innerWidth};
 const add=(k,v)=>{v=[...new Set(v)]; if(v.length)out[k]=v.slice(0,14);};
 const ctrls=[...scope.querySelectorAll(
   'button,a[href],input,select,textarea,summary,[role=button],[role=tab],[role=switch],[role=checkbox],[role=menuitem]')]
   .filter(vis);
 // 1 disabled without any reason a user can find
 add('disabledNoReason',ctrls.filter(e=>e.disabled||e.getAttribute('aria-disabled')==='true')
   .filter(e=>{
     if(e.title||e.getAttribute('aria-describedby'))return false;
     const near=(e.parentElement?txt(e.parentElement):'');
     return !/(add|enter|type|choose|select|first|need|connect|sign|wait|loading|unavailable|not available|no |empty|fill|write|pick|enable|turn on|set up|setup)/i.test(near.replace(name(e),''));
   })
   .map(e=>'"'+name(e).slice(0,34)+'" .'+(e.className||'').toString().slice(0,30)
     +' parent="'+(e.parentElement?txt(e.parentElement).slice(0,60):'')+'"'));
 // 2 duplicate accessible names for controls (ambiguous for SR/voice)
 const byName={};
 for(const e of ctrls){const n=name(e).toLowerCase(); if(!n||n.length<2)continue;
   (byName[n]=byName[n]||[]).push(e);}
 add('dupNames',Object.entries(byName).filter(([n,els])=>els.length>1
     &&!/^(save|cancel|close|delete|edit|remove|open|add|create|refresh|search|more|back|next|done|yes|no|copy|download|run|stop|start|pause|resume|view|show|hide|test|check|apply|reset|clear|send|upload|import|export|connect|disconnect|enable|disable|on|off)$/.test(n)===false)
   .map(([n,els])=>els.length+'x "'+n.slice(0,30)+'"'));
 add('dupNamesOther',Object.entries(byName).filter(([n,els])=>els.length>2)
   .map(([n,els])=>els.length+'x "'+n.slice(0,34)+'"'));
 // 3 label-in-name: visible text not inside aria-label (WCAG 2.5.3)
 add('labelNotInName',ctrls.filter(e=>e.getAttribute('aria-label')&&txt(e)
     &&txt(e).length>=2&&txt(e).length<=40)
   .filter(e=>!e.getAttribute('aria-label').toLowerCase()
     .includes(txt(e).toLowerCase().replace(/[^a-z0-9 ]/g,'').trim()))
   .map(e=>'vis="'+txt(e).slice(0,28)+'" aria="'+e.getAttribute('aria-label').slice(0,40)+'"'));
 // 4 truncated control text
 add('truncated',ctrls.filter(e=>e.tagName!=='INPUT'&&e.tagName!=='TEXTAREA')
   .filter(e=>e.scrollWidth>e.clientWidth+2&&txt(e))
   .map(e=>Math.round(e.getBoundingClientRect().width)+'px "'+txt(e).slice(0,36)
     +'" scrollW='+e.scrollWidth+' .'+(e.className||'').toString().slice(0,26)));
 // 5 title-only naming (invisible on touch)
 add('titleOnly',ctrls.filter(e=>!txt(e)&&!e.getAttribute('aria-label')
     &&!e.getAttribute('aria-labelledby')&&e.title)
   .map(e=>'"'+e.title.slice(0,34)+'" '+e.tagName));
 add('noName',ctrls.filter(e=>!name(e)&&!e.getAttribute('aria-labelledby'))
   .map(e=>e.tagName+' .'+(e.className||'').toString().slice(0,34)
     +' type='+(e.type||e.getAttribute('role')||'')));
 // 6 clickable non-controls
 add('clickableDivs',[...scope.querySelectorAll('div,span,li,td,tr,p,section,article')]
   .filter(vis).filter(e=>getComputedStyle(e).cursor==='pointer'
     &&!e.closest('button,a[href],label,summary,[role=button],[role=tab],select,input')
     &&e.tabIndex<0&&!e.getAttribute('role'))
   .filter(e=>{const r=e.getBoundingClientRect();return r.width<420&&r.height<160;})
   .map(e=>e.tagName+'.'+(e.className||'').toString().slice(0,32)+' "'+txt(e).slice(0,30)+'"'));
 // 7 required marker vs attr; type mismatches; spellcheck/autocap on machine fields
 const fields=[...scope.querySelectorAll('input,textarea,select')].filter(vis);
 add('requiredMismatch',fields.filter(e=>{
     const lab=e.closest('label'); const lt=lab?txt(lab):'';
     const marked=/\*|\(required\)/i.test(lt)||/\*$/.test((e.placeholder||'').trim());
     return marked&&!e.required&&e.getAttribute('aria-required')!=='true';})
   .map(e=>'"'+name(e).slice(0,34)+'"'));
 add('typeMismatch',fields.filter(e=>e.tagName==='INPUT').filter(e=>{
     const n=(name(e)+' '+(e.name||'')+' '+(e.id||'')).toLowerCase();
     return (/e-?mail/.test(n)&&e.type==='text'&&!/search|filter/.test(n))
       ||(/\b(url|link|website|endpoint|address of)\b/.test(n)&&e.type==='text'&&/url|link/.test(n))
       ||(/password/.test(n)&&e.type==='text');})
   .map(e=>e.type+' "'+name(e).slice(0,34)+'" auto='+(e.autocomplete||'-')));
 add('machineFieldSpell',fields.filter(e=>e.tagName!=='SELECT').filter(e=>{
     const n=(name(e)+' '+(e.name||'')).toLowerCase();
     return /(api key|token|secret|password|url|endpoint|code|command|path|model id|webhook)/.test(n)
       &&e.spellcheck!==false;})
   .map(e=>'"'+name(e).slice(0,34)+'" spellcheck='+e.spellcheck+' autocap='+(e.autocapitalize||'-')));
 add('emailNoAutocomplete',fields.filter(e=>e.type==='email'&&!e.autocomplete)
   .map(e=>'"'+name(e).slice(0,30)+'"'));
 // 8 status/result areas with text but no live semantics
 add('statusNoLive',[...scope.querySelectorAll(
     '[class*=status],[class*=result],[class*=output],[class*=notice],[class*=message]')]
   .filter(vis).filter(e=>txt(e)&&txt(e).length<220)
   .filter(e=>!e.getAttribute('aria-live')&&!e.getAttribute('role')
     &&!e.closest('[aria-live],[role=status],[role=alert]'))
   .filter(e=>!e.querySelector('button,input,select,textarea,a[href]'))
   .map(e=>'.'+(e.className||'').toString().slice(0,30)+' "'+txt(e).slice(0,44)+'"'));
 // 9 heading order skips
 const heads=[...scope.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis);
 const skips=[]; let prev=0;
 for(const h of heads){const l=+h.tagName[1];
   if(prev&&l>prev+1)skips.push('h'+prev+'->h'+l+' "'+txt(h).slice(0,30)+'"'); prev=l;}
 add('headingSkips',skips);
 // 10 jargon in buttons/labels/headings (plain-words check)
 const jargon=/\b(endpoint|payload|webhook|cron|latency|inference|embedding|vector store|rag|token(s)?(?!s? left)|api key|oauth|mcp|sdk|cli|json|yaml|regex|boolean|parameter|config(uration)?|instance|deploy(ment)?|runtime|backend|frontend|database|schema|query|cache|proxy|port|localhost|env(ironment)? variable|artifact|workflow|pipeline|orchestrat\w*|agent|prompt|model|provider|integration|automation|trigger|node|workspace|repository|branch|commit)\b/i;
 add('jargonControls',ctrls.filter(e=>jargon.test(name(e))&&name(e).length<60)
   .map(e=>'"'+name(e).slice(0,44)+'"'));
 add('jargonHeadings',heads.filter(h=>jargon.test(txt(h)))
   .map(h=>h.tagName+' "'+txt(h).slice(0,44)+'"'));
 // 11 tiny text in scope
 add('tinyText',[...scope.querySelectorAll('p,span,div,li,td,label,small')]
   .filter(vis).filter(e=>txt(e)&&e.children.length===0)
   .filter(e=>parseFloat(getComputedStyle(e).fontSize)<11)
   .map(e=>getComputedStyle(e).fontSize+' "'+txt(e).slice(0,36)+'"'));
 // 12 adjacent target overlap / <2px gap between distinct buttons in a row
 const btns=ctrls.filter(e=>e.tagName==='BUTTON'||e.getAttribute('role')==='button');
 const tight=[];
 for(let i=0;i<btns.length;i++)for(let j=i+1;j<btns.length;j++){
   const a=btns[i].getBoundingClientRect(),b=btns[j].getBoundingClientRect();
   const ox=Math.min(a.right,b.right)-Math.max(a.left,b.left);
   const oy=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
   if(ox>2&&oy>2)tight.push('OVERLAP "'+name(btns[i]).slice(0,20)+'" / "'+name(btns[j]).slice(0,20)+'"');
 }
 add('targetOverlap',tight);
 // clipped
 add('clipped',ctrls.filter(b=>{const r=b.getBoundingClientRect();
    return r.right>innerWidth+1||r.left<-1;})
  .map(b=>{const r=b.getBoundingClientRect();
    return '"'+name(b).slice(0,24)+'" '+Math.round(r.left)+'..'+Math.round(r.right);}));
 return out;
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    print(f"\n== {label} {json.dumps(keep)}", flush=True)

def settle(p):
    p.evaluate("""()=>{const r=document.querySelector('#toolViewBody');
      let n=r; while(n){n.scrollTop=n.scrollHeight;n=n.parentElement;}
      scrollTo(0,document.body.scrollHeight);}""")
    p.wait_for_timeout(700)
    p.evaluate("()=>scrollTo(0,0)")

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix49scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F49_MODE", "tools")
    only = os.environ.get("F49_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    sizes = [(int(x), 900 if int(x) > 500 else 700)
             for x in os.environ.get("F49_W", "320,390").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in sizes:
            c = browser.new_context(viewport={"width": w, "height": h},
                                    has_touch=w <= 900, is_mobile=w < 500,
                                    service_workers="block")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, "fix49scr")
            print("MODE", mode, w, flush=True)
            if mode == "settingscats":
                p.keyboard.press("Control+,"); p.wait_for_timeout(1800)
                cats = p.evaluate("""()=>[...document.querySelectorAll('.sp-cat')]
                  .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim())""")
                print("CATS", cats, flush=True)
                for cat in cats:
                    try:
                        p.evaluate("""(t)=>{const e=[...document.querySelectorAll('.sp-cat')]
                          .find(x=>x.innerText.trim()===t); e&&e.click();}""", cat)
                        p.wait_for_timeout(1100); settle(p)
                        show(f"settings:{cat}@{w}", p.evaluate(AUDIT))
                    except Exception as e:
                        print("err cat", cat, str(e)[:120], flush=True)
                c.close(); continue
            for tool in tools:
                try:
                    if not open_tool(p, tool):
                        continue
                    settle(p)
                    if mode == "zoom":
                        # 200% text zoom simulation
                        p.evaluate("()=>{document.documentElement.style.fontSize='32px';}")
                        p.wait_for_timeout(500)
                        show(f"zoom200:{tool}@{w}", p.evaluate(AUDIT))
                        p.evaluate("()=>{document.documentElement.style.fontSize='';}")
                    elif mode == "subtabs":
                        tabs = p.evaluate(r"""()=>{
                          const more=document.querySelector('#toolViewBody .sg-tab-more');
                          if(more&&more.getAttribute('aria-expanded')!=='true')more.click();
                          return [...document.querySelectorAll('#toolViewBody [role=tab]')]
                            .map(t=>(t.innerText||'').trim().replace(/\s+/g,' '));}""")
                        p.wait_for_timeout(350)
                        for tab in tabs:
                            ok = p.evaluate(r"""(t)=>{const e=[...document.querySelectorAll(
                              '#toolViewBody [role=tab]')].find(x=>(x.innerText||'')
                              .trim().replace(/\s+/g,' ')===t);
                              if(!e)return false; e.click(); return true;}""", tab)
                            if not ok: continue
                            p.wait_for_timeout(1000); settle(p)
                            show(f"{tool}>{tab}@{w}", p.evaluate(AUDIT))
                    else:
                        show(f"{tool}@{w}", p.evaluate(AUDIT))
                except Exception as e:
                    print("err", tool, w, str(e)[:130], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run
    harness.main()
