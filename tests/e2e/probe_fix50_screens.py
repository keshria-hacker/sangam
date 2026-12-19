"""FIX50-C probe: dark / RTL / text-spacing (WCAG 1.4.12) /
forced-colors / 768+1440 targets / keyboard focus visibility /
empty-state-without-action, across all tools.
Env F50_MODE=base|dark|rtl|spacing|forced F50_W=320,390,768,1440 F50_ONLY=
Run: TMPDIR=/dev/shm/s50c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix50_screens.py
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
 if(!document.getElementById('f50-cv')){const st=document.createElement('style');st.id='f50-cv';
   st.textContent='*{content-visibility:visible!important}';document.head.appendChild(st);}
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('.sr-only,[aria-hidden="true"]')
     &&getComputedStyle(el).visibility!=='hidden';}catch(e){return false;}};
 const txt=el=>(el.innerText||'').trim().replace(/\s+/g,' ');
 const name=el=>(el.getAttribute('aria-label')||txt(el)||el.value||el.title||el.placeholder||'').trim();
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const out={overflow:document.documentElement.scrollWidth-innerWidth};
 const add=(k,v)=>{v=[...new Set(v)]; if(v.length)out[k]=v.slice(0,12);};
 const ctrls=[...scope.querySelectorAll(
   'button,a[href],input,select,textarea,summary,[role=button],[role=tab],[role=switch],[role=checkbox],[role=menuitem]')]
   .filter(vis).filter(e=>e.type!=='hidden');
 add('clipped',ctrls.filter(b=>{const r=b.getBoundingClientRect();
    return (r.right>innerWidth+1||r.left<-1)
      &&!b.closest('[class*=scroll],[class*=strip],[class*=tabs]');})
  .map(b=>{const r=b.getBoundingClientRect();
    return '"'+name(b).slice(0,24)+'" '+Math.round(r.left)+'..'+Math.round(r.right)
      +' .'+(b.className||'').toString().slice(0,24);}));
 // small targets: height<40 or width<24 (44 is the phone goal; report both)
 add('targetHlt40',ctrls.filter(e=>e.getBoundingClientRect().height<40)
   .map(e=>Math.round(e.getBoundingClientRect().width)+'x'
     +Math.round(e.getBoundingClientRect().height)+' "'+name(e).slice(0,26)
     +'" .'+(e.className||'').toString().slice(0,26)));
 add('targetWlt24',ctrls.filter(e=>e.getBoundingClientRect().width<24)
   .map(e=>Math.round(e.getBoundingClientRect().width)+'x'
     +Math.round(e.getBoundingClientRect().height)+' "'+name(e).slice(0,26)+'"'));
 // vertical text clipping (fixed heights) — text-spacing killer
 add('vClip',[...scope.querySelectorAll('button,a,p,span,div,li,label,h2,h3,h4,td')]
   .filter(vis).filter(e=>txt(e)&&e.children.length<=2)
   .filter(e=>{const s=getComputedStyle(e);
     return e.scrollHeight>e.clientHeight+3&&['hidden','clip'].includes(s.overflowY);})
   .map(e=>'"'+txt(e).slice(0,34)+'" sh'+e.scrollHeight+'/ch'+e.clientHeight
     +' .'+(e.className||'').toString().slice(0,26)));
 add('hTrunc',ctrls.filter(e=>e.tagName!=='INPUT'&&e.tagName!=='TEXTAREA'&&e.tagName!=='SELECT')
   .filter(e=>e.scrollWidth>e.clientWidth+2&&txt(e))
   .map(e=>Math.round(e.getBoundingClientRect().width)+'px "'+txt(e).slice(0,34)
     +'" sw='+e.scrollWidth+' .'+(e.className||'').toString().slice(0,24)));
 // contrast (leaf text vs nearest opaque ancestor bg)
 const parse=c=>{const m=c.match(/rgba?\(([^)]+)\)/);if(!m)return null;
   const p=m[1].split(',').map(Number);return{r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1};};
 const lum=({r,g,b})=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b);};
 const effBg=el=>{let n=el;while(n){const s=getComputedStyle(n);
     if(s.backgroundImage&&s.backgroundImage!=='none')return null;
     const c=parse(s.backgroundColor);if(c&&c.a>0.92)return c;n=n.parentElement;}
   return{r:255,g:255,b:255,a:1};};
 add('lowContrast',[...scope.querySelectorAll('p,span,li,td,label,small,button,a,h2,h3,h4,div')]
   .filter(vis).filter(e=>txt(e)&&e.children.length===0&&txt(e).length>=3)
   .filter(e=>!e.closest('[disabled],[aria-disabled="true"]')&&!e.disabled)
   .map(e=>{const s=getComputedStyle(e),fg=parse(s.color),bg=effBg(e);
     if(!fg||!bg||fg.a<0.92)return null;
     const L1=lum(fg),L2=lum(bg),ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
     const fs=parseFloat(s.fontSize),large=fs>=24||(fs>=18.66&&+s.fontWeight>=700);
     return ratio<(large?3:4.5)?ratio.toFixed(2)+' '+fs+'px "'+txt(e).slice(0,32)
       +'" fg='+s.color+' .'+(e.className||'').toString().slice(0,22):null;})
   .filter(Boolean));
 // empty states with no action nearby (dead ends)
 add('emptyNoAction',[...scope.querySelectorAll('p,div,span,li')]
   .filter(vis).filter(e=>e.children.length===0)
   .filter(e=>/^(no |nothing|empty|not set up|none yet)/i.test(txt(e))&&txt(e).length<90)
   .filter(e=>{let n=e;for(let i=0;i<4&&n;i++){n=n.parentElement;
     if(n&&n.querySelector('button,a[href],input,select'))return false;}return true;})
   .map(e=>'"'+txt(e).slice(0,50)+'"'));
 // forced-colors: borderless controls whose fill is stripped
 if(matchMedia('(forced-colors: active)').matches){
   add('fcBorderless',ctrls.filter(e=>e.tagName==='BUTTON'||e.getAttribute('role')==='button')
     .filter(e=>{const s=getComputedStyle(e);
       return parseFloat(s.borderTopWidth)===0&&parseFloat(s.borderLeftWidth)===0;})
     .map(e=>'"'+name(e).slice(0,28)+'" .'+(e.className||'').toString().slice(0,28)));
   add('fcNoBorderField',ctrls.filter(e=>['INPUT','SELECT','TEXTAREA'].includes(e.tagName))
     .filter(e=>{const s=getComputedStyle(e);
       return parseFloat(s.borderTopWidth)===0&&parseFloat(s.borderBottomWidth)===0;})
     .map(e=>e.tagName+' "'+name(e).slice(0,28)+'" .'+(e.className||'').toString().slice(0,28)));
 }
 return out;
}"""

FOCUS_CHECK = r"""() => {
 const e=document.activeElement;
 if(!e||e===document.body)return null;
 const root=document.querySelector('#toolViewBody');
 if(root&&root.checkVisibility()&&!root.contains(e))return null;
 const s=getComputedStyle(e);
 const ring=s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>0;
 const shadow=s.boxShadow&&s.boxShadow!=='none';
 // parent ring (search rows / composer style)
 let parentRing=false,n=e.parentElement;
 for(let i=0;i<2&&n;i++,n=n.parentElement){const ps=getComputedStyle(n);
   if((ps.outlineStyle!=='none'&&parseFloat(ps.outlineWidth)>0)
     ||(ps.boxShadow&&ps.boxShadow!=='none'))parentRing=true;}
 if(ring||shadow||parentRing)return null;
 const nm=(e.getAttribute('aria-label')||e.innerText||e.value||e.placeholder||'')
   .trim().replace(/\s+/g,' ').slice(0,30);
 return e.tagName+' "'+nm+'" .'+(e.className||'').toString().slice(0,30)
   +' border='+s.borderTopWidth+' '+s.borderTopColor;
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    print(f"\n== {label} {json.dumps(keep)}", flush=True)

def settle(p):
    p.evaluate("""()=>{const r=document.querySelector('#toolViewBody');
      let n=r; while(n){n.scrollTop=n.scrollHeight;n=n.parentElement;}
      scrollTo(0,document.body.scrollHeight);}""")
    p.wait_for_timeout(600)
    p.evaluate("()=>scrollTo(0,0)")

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix50scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F50_MODE", "base")
    only = os.environ.get("F50_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    sizes = [(int(x), 1000 if int(x) > 500 else 760)
             for x in os.environ.get("F50_W", "390").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in sizes:
            kw = {}
            if mode == "dark":
                kw["color_scheme"] = "dark"
            if mode == "forced":
                kw["forced_colors"] = "active"
            c = browser.new_context(viewport={"width": w, "height": h},
                                    has_touch=w <= 900, is_mobile=w < 500,
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, "fix50scr")
            if mode == "dark":
                p.evaluate("()=>document.documentElement.setAttribute('data-theme','dark')")
            if mode == "rtl":
                p.evaluate("()=>{document.documentElement.dir='rtl';}")
            print("MODE", mode, w, flush=True)
            for tool in tools:
                try:
                    if not open_tool(p, tool):
                        continue
                    if mode == "dark":
                        p.evaluate("()=>document.documentElement.setAttribute('data-theme','dark')")
                    if mode == "rtl":
                        p.evaluate("()=>{document.documentElement.dir='rtl';}")
                    if mode == "spacing":
                        p.evaluate("""()=>{const st=document.createElement('style');
                          st.id='f50-spacing';st.textContent=
                          '*{line-height:1.5!important;letter-spacing:0.12em!important;'
                          +'word-spacing:0.16em!important} p{margin-bottom:2em!important}';
                          document.head.appendChild(st);}""")
                    p.wait_for_timeout(400)
                    settle(p)
                    show(f"{mode}:{tool}@{w}", p.evaluate(AUDIT))
                    if mode == "base" and os.environ.get("F50_FOCUS"):
                        # keyboard-walk focus inside the tool
                        p.evaluate("""()=>{const r=document.querySelector('#toolViewBody');
                          const f=r&&r.querySelector('button,input,select,textarea,a[href],[tabindex]');
                          f&&f.focus();}""")
                        bad = []
                        for _ in range(45):
                            p.keyboard.press("Tab")
                            p.wait_for_timeout(60)
                            r = p.evaluate(FOCUS_CHECK)
                            if r and r not in bad:
                                bad.append(r)
                        if bad:
                            print(f"   FOCUS-NO-RING {tool}@{w} {json.dumps(bad[:10])}",
                                  flush=True)
                    if mode == "spacing":
                        p.evaluate("()=>document.getElementById('f50-spacing')?.remove()")
                except Exception as e:
                    print("err", tool, w, str(e)[:130], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run
    harness.main()
