"""FIX46-C probe: premium alignment/placement fresh angles.
Touch target size, iOS-zoom input font, multiple primary actions,
destructive-next-to-primary, button label case/jargon inventory,
icon-text vertical centering, clipped controls (edge beyond viewport
but page overflow 0), descender clipping, broken/distorted images,
font-family off-token, radius/shadow variance, placeholder contrast,
label colon inconsistency, switch/checkbox size, CLS per tool.
Modes: tools|settings|dark|interact  Env F46_ONLY,F46_W,F46_MODE
Run: TMPDIR=/dev/shm/sangam-fix46c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix46_screens.py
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
 if(!document.getElementById('f46-cv')){
   const st=document.createElement('style'); st.id='f46-cv';
   st.textContent='*{content-visibility:visible!important}';
   document.head.appendChild(st);}
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('.sr-only')&&getComputedStyle(el).visibility!=='hidden';}catch(e){return false;}};
 const name=el=>(el.getAttribute('aria-label')||el.innerText||el.value||el.title||el.placeholder||'')
   .trim().replace(/\s+/g,' ');
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const out={overflow:document.documentElement.scrollWidth-innerWidth};
 const add=(k,v)=>{v=[...new Set(v)]; if(v.length)out[k]=v.slice(0,14);};
 const btns=[...scope.querySelectorAll('button,[role=button],a[href],input[type=checkbox],input[type=radio],select,summary')].filter(vis);

 // 1 touch targets: height or width < 40 (report <36 separately in text)
 add('smallTargets', btns.filter(b=>{const r=b.getBoundingClientRect();
   return (r.height<36||r.width<24)&&b.tagName!=='A';})
   .map(b=>{const r=b.getBoundingClientRect();
     return Math.round(r.width)+'x'+Math.round(r.height)+' "'+name(b).slice(0,26)+'" .'+(b.className||'').toString().slice(0,24);}));

 // 2 iOS zoom: text inputs font <16 at phone width
 if(innerWidth<500) add('iosZoomInputs',
   [...scope.querySelectorAll('input,select,textarea')].filter(e=>vis(e)
     &&!['checkbox','radio','range','color','file','hidden'].includes(e.type)
     &&parseFloat(getComputedStyle(e).fontSize)<16)
   .map(e=>getComputedStyle(e).fontSize+' "'+name(e).slice(0,26)+'"'));

 // 3 multiple primary actions visible
 const prim=btns.filter(b=>/\b(primary|btn-primary|is-primary)\b/.test(b.className||''));
 if(prim.length>1) out.multiplePrimary=prim.map(b=>'"'+name(b).slice(0,26)+'"');

 // 4 destructive adjacent to primary (same parent, neighbours)
 const adj=[];
 for(const b of prim){
   const sibs=[...(b.parentElement?.children||[])];
   const i=sibs.indexOf(b);
   for(const s of [sibs[i-1],sibs[i+1]]){
     if(s&&/\b(danger|destructive|delete)\b/i.test((s.className||'')+' '+name(s)))
       adj.push('"'+name(s).slice(0,20)+'" next to primary "'+name(b).slice(0,20)+'"');
   }
 }
 add('dangerNextToPrimary',adj);

 // 5 button label style: ALL CAPS, Title Case Every Word, trailing punctuation, jargon
 const lab=[];
 for(const b of btns.filter(x=>x.tagName==='BUTTON')){
   const t=(b.innerText||'').trim().replace(/\s+/g,' ');
   if(!t)continue;
   if(t.length>3&&t===t.toUpperCase()&&/[A-Z]/.test(t)) lab.push('ALLCAPS "'+t.slice(0,28)+'"');
   if(/[!]$/.test(t)) lab.push('exclaim "'+t.slice(0,28)+'"');
   if(/\b(submit|execute|invoke|utilize|configure|provision|instantiate)\b/i.test(t)) lab.push('jargon "'+t.slice(0,28)+'"');
   const words=t.split(' ');
   if(words.length>=3&&words.every(w=>/^[A-Z]/.test(w)||/^(a|an|the|to|of|in|on|for|and|or)$/.test(w))
      &&words.some(w=>w.length>3)) lab.push('TitleCase "'+t.slice(0,32)+'"');
 }
 add('labelStyle',lab);

 // 6 icon+text vertical centering: icon centre vs text node centre offset >3px
 const ico=[];
 for(const b of btns){
   const i=b.querySelector(':scope > i[class*=fa-],:scope > svg');
   if(!i||!(b.innerText||'').trim())continue;
   const ir=i.getBoundingClientRect(); if(!ir.height)continue;
   // text range rect
   let tr=null;
   for(const n of b.childNodes){ if(n.nodeType===3&&n.textContent.trim()){
     const rg=document.createRange(); rg.selectNodeContents(n);
     tr=rg.getBoundingClientRect(); break; } }
   if(!tr||!tr.height)continue;
   const off=Math.abs((ir.top+ir.height/2)-(tr.top+tr.height/2));
   if(off>3.5) ico.push(off.toFixed(1)+'px "'+name(b).slice(0,24)+'"');
 }
 add('iconTextMisalign',ico);

 // 7 clipped controls: interactive extends beyond viewport horizontally
 add('clippedControls', btns.filter(b=>{const r=b.getBoundingClientRect();
   return r.right>innerWidth+1||r.left<-1;})
   .map(b=>{const r=b.getBoundingClientRect();
     return '"'+name(b).slice(0,24)+'" '+Math.round(r.left)+'..'+Math.round(r.right)+' vw='+innerWidth;}));

 // 8 descender/text clipping: overflow hidden + scrollHeight>clientHeight+2 on text blocks
 const clip=[];
 for(const e of scope.querySelectorAll('button,h1,h2,h3,h4,p,span,div,label,li,td,th')){
   if(!vis(e)||e.children.length>2)continue;
   const s=getComputedStyle(e);
   if((s.overflowY==='hidden'||s.overflow==='hidden')&&e.scrollHeight>e.clientHeight+3
      &&(e.innerText||'').trim()&&s.textOverflow!=='ellipsis')
     clip.push(e.tagName+' '+e.clientHeight+'/'+e.scrollHeight+' "'+e.innerText.trim().slice(0,28)+'"');
 }
 add('textClipped',clip);

 // 9 images broken / distorted
 const img=[];
 for(const i of scope.querySelectorAll('img')){
   if(!vis(i))continue;
   if(i.complete&&i.naturalWidth===0) img.push('broken "'+(i.alt||i.src.slice(-30))+'"');
   else if(i.naturalWidth){const r=i.getBoundingClientRect();
     const nr=i.naturalWidth/i.naturalHeight, rr=r.width/r.height;
     if(Math.abs(nr-rr)/nr>0.08&&getComputedStyle(i).objectFit==='fill')
       img.push('distorted '+nr.toFixed(2)+'->'+rr.toFixed(2)+' "'+(i.alt||'').slice(0,24)+'"');}
 }
 add('imageIssues',img);

 // 10 font-family off-token: distinct families in scope
 const fams={};
 for(const e of scope.querySelectorAll('button,input,select,textarea,p,h1,h2,h3,label,li,td')){
   if(!vis(e))continue;
   const f=getComputedStyle(e).fontFamily.split(',')[0].replace(/["']/g,'').trim();
   (fams[f]=fams[f]||[]).push(name(e).slice(0,18));
 }
 const famKeys=Object.keys(fams);
 if(famKeys.length>2) out.fontFamilies=famKeys.map(f=>f+' x'+fams[f].length+' e.g. '+fams[f][0]);

 // 11 radius variance on buttons/cards
 const radii={};
 for(const b of btns.filter(x=>x.tagName==='BUTTON')){
   const r=getComputedStyle(b).borderRadius; radii[r]=(radii[r]||0)+1;
 }
 const rk=Object.entries(radii).filter(([,n])=>n>=1);
 if(rk.length>4) out.buttonRadii=rk.map(([r,n])=>r+' x'+n);

 // 12 placeholder contrast (approx vs element bg chain)
 const lum=c=>{const m=c.match(/[\d.]+/g).map(Number);
   const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(m[0])+0.7152*f(m[1])+0.0722*f(m[2]);};
 const bgOf=e=>{let n=e;while(n){const b=getComputedStyle(n).backgroundColor;
   if(b&&!/rgba\(0, 0, 0, 0\)|transparent/.test(b))return b;n=n.parentElement;}
   return 'rgb(255,255,255)';};
 const ph=[];
 for(const e of scope.querySelectorAll('input[placeholder],textarea[placeholder]')){
   if(!vis(e))continue;
   let pc; try{pc=getComputedStyle(e,'::placeholder').color;}catch(_){continue;}
   if(!pc)continue;
   const L1=lum(pc),L2=lum(bgOf(e));
   const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
   if(ratio<3) ph.push(ratio.toFixed(2)+' "'+name(e).slice(0,26)+'" ph="'+e.placeholder.slice(0,22)+'"');
 }
 add('placeholderContrast',ph);

 // 13 label colon inconsistency within screen
 const labels=[...scope.querySelectorAll('label')].filter(vis)
   .map(l=>(l.innerText||'').trim().split('\n')[0]).filter(Boolean);
 const colon=labels.filter(t=>/:$/.test(t)), nocolon=labels.filter(t=>!/:$/.test(t)&&t.length<40);
 if(colon.length&&nocolon.length) out.labelColonMix=['colon: '+colon.slice(0,3).join(' | '),
   'no-colon: '+nocolon.slice(0,3).join(' | ')];

 // 14 checkbox/radio/switch rendered size <18
 add('tinyChecks',[...scope.querySelectorAll('input[type=checkbox],input[type=radio]')]
   .filter(e=>{if(!vis(e))return false;const r=e.getBoundingClientRect();
     const lab=e.closest('label');const lr=lab?lab.getBoundingClientRect():r;
     return r.width<18&&lr.height<36;})
   .map(e=>{const r=e.getBoundingClientRect();
     return Math.round(r.width)+'x'+Math.round(r.height)+' "'+name(e).slice(0,24)+'"';}));

 // 15 button text wraps 2+ lines while siblings single (ragged row) / button height outliers
 const heights=btns.filter(b=>b.tagName==='BUTTON').map(b=>Math.round(b.getBoundingClientRect().height));
 const hcount={}; heights.forEach(h=>hcount[h]=(hcount[h]||0)+1);
 const hkeys=Object.keys(hcount).map(Number);
 if(hkeys.length&&Math.max(...hkeys)-Math.min(...hkeys)>22)
   out.buttonHeightSpread=Object.entries(hcount).map(([h,n])=>h+'px x'+n);

 // 16 CLS so far
 if(window.__cls!==undefined) out.cls=Math.round(window.__cls*1000)/1000;
 return out;
}"""

DEEP = r"""() => {
 if(!document.getElementById('f46-cv')){const st=document.createElement('style');st.id='f46-cv';st.textContent='*{content-visibility:visible!important}';document.head.appendChild(st);}
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('.sr-only');}catch(e){return false;}};
 const name=el=>(el.getAttribute('aria-label')||el.innerText||el.value||el.title||el.placeholder||'')
   .trim().replace(/\s+/g,' ');
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const out={overflow:document.documentElement.scrollWidth-innerWidth};
 const add=(k,v)=>{v=[...new Set(v)]; if(v.length)out[k]=v.slice(0,14);};

 // active subnav item fully visible?
 const act=[];
 for(const e of document.querySelectorAll('[aria-current="page"],[aria-selected="true"]')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.left<-1||r.right>innerWidth+1)
     act.push('"'+name(e).slice(0,24)+'" '+Math.round(r.left)+'..'+Math.round(r.right));
 }
 add('activeNavClipped',act);

 // 1px headings: class?
 add('tinyHeadings',[...scope.querySelectorAll('h1,h2,h3,h4')].filter(e=>vis(e)
   &&e.getBoundingClientRect().height<=2)
   .map(e=>e.tagName+'.'+(e.className||'')+' "'+name(e).slice(0,24)+'"'));

 // same-row control height misalignment: flex/grid row children controls heights differ >4
 const rowMis=[];
 for(const row of scope.querySelectorAll('*')){
   const s=getComputedStyle(row);
   if(s.display!=='flex'||s.flexDirection!=='row')continue;
   const kids=[...row.children].filter(k=>vis(k)
     &&(k.matches('button,select,input,a[href]')||k.querySelector(':scope > button,:scope > select,:scope > input')));
   if(kids.length<2)continue;
   const hs=kids.map(k=>{const c=k.matches('button,select,input,a[href]')?k
     :k.querySelector(':scope > button,:scope > select,:scope > input');
     return {h:Math.round(c.getBoundingClientRect().height),n:name(c).slice(0,18),
             top:Math.round(c.getBoundingClientRect().top)};});
   const tops=new Set(hs.map(x=>x.top));
   if(tops.size===1&&Math.max(...hs.map(x=>x.h))-Math.min(...hs.map(x=>x.h))>4)
     rowMis.push(hs.map(x=>x.h+' "'+x.n+'"').join(' vs '));
 }
 add('rowHeightMisalign',rowMis);

 // checkbox/radio label row height (desktop comfort) + gap checkbox to text
 const labH=[];
 for(const e of scope.querySelectorAll('input[type=checkbox],input[type=radio]')){
   if(!vis(e))continue;
   const lab=e.closest('label');
   const h=lab?Math.round(lab.getBoundingClientRect().height):Math.round(e.getBoundingClientRect().height);
   if(h<32) labH.push(h+'px "'+name(e).slice(0,26)+'" lab='+(lab?lab.className:'none'));
 }
 add('checkLabelShort',labH);

 // panel/card left edges variance within scope (ragged)
 const edges={};
 for(const e of scope.querySelectorAll('.sg-panel,.lib-card,.hub-card,section')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.width<200)continue;
   const k=Math.round(r.left); edges[k]=(edges[k]||0)+1;
 }
 const ek=Object.entries(edges).map(([k,n])=>[+k,n]).sort((a,b)=>b[1]-a[1]);
 if(ek.length>3){ out.panelLeftEdges=ek.slice(0,8).map(([k,n])=>k+' x'+n);
   out.edgeDetail=[...scope.querySelectorAll('.sg-panel,.lib-card,.hub-card,section')]
     .filter(e=>vis(e)&&e.getBoundingClientRect().width>=200)
     .slice(0,24).map(e=>Math.round(e.getBoundingClientRect().left)+' '
       +e.tagName+'.'+(e.className||'').toString().slice(0,30)+' "'+name(e).slice(0,22)+'"'); }

 // inputs/selects/buttons height inventory (system consistency)
 const ih={};
 for(const e of scope.querySelectorAll('input,select,button')){
   if(!vis(e)||['checkbox','radio','range','color','file','hidden'].includes(e.type))continue;
   const h=Math.round(e.getBoundingClientRect().height);
   const k=e.tagName+' '+h; ih[k]=(ih[k]||0)+1;
 }
 out.controlHeights=Object.entries(ih).map(([k,n])=>k+' x'+n);
 add('shortControls',[...scope.querySelectorAll('button,input,select')]
   .filter(e=>vis(e)&&!['checkbox','radio','range','color','file','hidden'].includes(e.type)
     &&(e.getBoundingClientRect().height<40||e.getBoundingClientRect().height>46))
   .map(e=>Math.round(e.getBoundingClientRect().height)+' "'+name(e).slice(0,26)+'" .'+(e.className||'').toString().slice(0,26)
     +' parent=.'+(e.parentElement?.className||'').toString().slice(0,30)
     +' cs='+(()=>{const c=getComputedStyle(e);return c.fontSize+' pad='+c.padding+' w='+Math.round(e.getBoundingClientRect().width)+' match='+e.matches('.tool-tab-body :is(.vs-controls) :not(:has(> label)) :is(.btn-secondary)')+' kids='+[...e.parentElement.children].map(k=>k.tagName).join(',');})()));

 // text touching panel edge: direct text block left == panel left (no padding)
 const touch=[];
 for(const e of scope.querySelectorAll('.sg-panel > p,.sg-panel > h3,.sg-panel > h4,.sg-panel > label')){
   if(!vis(e))continue;
   const p=e.closest('.sg-panel'); if(!p)continue;
   const er=e.getBoundingClientRect(), pr=p.getBoundingClientRect();
   if(er.left-pr.left<8||pr.right-er.right<2)
     touch.push('"'+name(e).slice(0,26)+'" insetL='+Math.round(er.left-pr.left)+' insetR='+Math.round(pr.right-er.right));
 }
 add('textTouchingEdge',touch);

 // buttons with icon only but no title (DESIGN: title+aria-label)
 add('iconOnlyNoTitle',[...scope.querySelectorAll('button')]
   .filter(b=>vis(b)&&!(b.innerText||'').trim()&&b.querySelector('i,svg')&&!b.title)
   .map(b=>'"'+name(b).slice(0,26)+'"'));

 // disabled controls without reason nearby (no title, no describedby)
 add('disabledNoReason',[...scope.querySelectorAll('button:disabled,select:disabled,input:disabled')]
   .filter(e=>vis(e)&&!e.title&&!e.getAttribute('aria-describedby'))
   .map(e=>'"'+name(e).slice(0,26)+'"'));

 // summary/disclosure height + chevron presence
 add('summaryShort',[...scope.querySelectorAll('summary')].filter(e=>vis(e)
   &&(e.getBoundingClientRect().height<40||e.getBoundingClientRect().height>46))
   .map(e=>Math.round(e.getBoundingClientRect().height)+' "'+name(e).slice(0,26)+'"'));

 // long unbroken visible words overflowing their box
 const lw=[];
 for(const e of scope.querySelectorAll('p,li,td,span,div,h3,h4,label')){
   if(!vis(e)||e.children.length)continue;
   if(e.scrollWidth>e.clientWidth+4&&getComputedStyle(e).overflowX==='visible'
      &&(e.innerText||'').trim())
     lw.push(e.tagName+' '+e.clientWidth+'/'+e.scrollWidth+' "'+e.innerText.trim().slice(0,30)+'"');
 }
 add('wordOverflow',lw);

 // ellipsis truncation without title/full text anywhere
 const trunc=[];
 for(const e of scope.querySelectorAll('*')){
   if(!vis(e)||e.children.length>1)continue;
   const s=getComputedStyle(e);
   if(s.textOverflow==='ellipsis'&&e.scrollWidth>e.clientWidth+2&&(e.innerText||'').trim()
      &&!e.title&&!e.closest('[title]'))
     trunc.push(e.tagName+'.'+(e.className||'').toString().slice(0,24)+' "'+e.innerText.trim().slice(0,36)+'"');
 }
 add('ellipsisNoTitle',trunc);

 // disabled look: opacity 1 + cursor pointer/default + same colour as enabled
 const dis=[];
 for(const e of scope.querySelectorAll('button:disabled,select:disabled,input:disabled')){
   if(!vis(e))continue; const s=getComputedStyle(e);
   if(s.opacity==='1'&&s.cursor!=='not-allowed'&&s.cursor!=='wait')
     dis.push('"'+name(e).slice(0,26)+'" cursor='+s.cursor+' .'+(e.className||'').toString().slice(0,24));
 }
 add('disabledLooksEnabled',dis);

 // empty-state panels: "No ..." text, no action button in same panel
 const empt=[];
 for(const e of scope.querySelectorAll('.sg-panel,section,.lib-section')){
   if(!vis(e))continue;
   const t=(e.innerText||'');
   if(/\bNo [a-z]+ (yet|found|connected|saved)\b|Nothing (here|yet)|not set up yet/i.test(t)
      &&!e.querySelector('button:not([disabled]),a[href]'))
     empt.push('"'+t.trim().replace(/\s+/g,' ').slice(0,60)+'"');
 }
 add('emptyNoAction',empt);

 // checkbox/radio vertical alignment vs label text centre
 const chk=[];
 for(const e of scope.querySelectorAll('input[type=checkbox],input[type=radio]')){
   if(!vis(e))continue; const lab=e.closest('label'); if(!lab)continue;
   const er=e.getBoundingClientRect();
   let tr=null;
   for(const n of lab.childNodes){ if(n.nodeType===3&&n.textContent.trim()){
     const rg=document.createRange(); rg.selectNodeContents(n);
     tr=rg.getBoundingClientRect(); break; } }
   if(!tr||!tr.height)continue;
   const off=Math.abs((er.top+er.height/2)-(tr.top+tr.height/2));
   if(off>4) chk.push(off.toFixed(1)+'px box='+Math.round(er.width)+'x'+Math.round(er.height)
     +' "'+name(e).slice(0,26)+'"');
 }
 add('checkMisalign',chk);
 return out;
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    print(f"\n== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix46scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F46_MODE", "tools")
    only = os.environ.get("F46_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    sizes = [(int(x), 900 if int(x) > 500 else 844)
             for x in os.environ.get("F46_W", "1440,390").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in sizes:
            c = browser.new_context(viewport={"width": w, "height": h},
                                    has_touch=w < 500, is_mobile=w < 500,
                                    service_workers="block",
                                    color_scheme="dark" if mode == "dark" else "light")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            if mode == "dark":
                c.add_init_script("localStorage.setItem('sangam-theme','dark');")
            p = c.new_page(); p.set_default_timeout(9000)
            if mode == "chrome":
                p.goto(furl, wait_until="domcontentloaded", timeout=60000)
                p.wait_for_timeout(1600)
                show(f"welcome@{w}", p.evaluate(AUDIT))
                show(f"welcome-deep@{w}", p.evaluate(DEEP))
                try:
                    p.get_by_role("button", name="Begin").click(); p.wait_for_timeout(700)
                except Exception as e:
                    print("begin err", str(e)[:90])
                show(f"login@{w}", p.evaluate(AUDIT))
                show(f"login-deep@{w}", p.evaluate(DEEP))
                # empty submit error state
                try:
                    p.locator("#authSubmit").click(); p.wait_for_timeout(900)
                    show(f"login-empty-submit@{w}", p.evaluate(AUDIT))
                    print("AUTH ERR", w, p.evaluate("""()=>[...document.querySelectorAll(
                      '#authOverlay [role=alert],#authOverlay .auth-error,#authOverlay [aria-invalid]')]
                      .filter(e=>e.checkVisibility()).map(e=>e.tagName+' "'+(e.innerText||e.getAttribute('aria-label')||'').trim().slice(0,50)+'"')"""), flush=True)
                except Exception as e:
                    print("auth submit err", str(e)[:90])
                # register / forgot toggles if present
                for label in ["Create account", "Register", "Forgot", "Forgot password"]:
                    try:
                        b = p.get_by_role("button", name=label)
                        if b.count() and b.first.is_visible():
                            b.first.click(); p.wait_for_timeout(700)
                            show(f"auth:{label}@{w}", p.evaluate(AUDIT))
                            show(f"auth-deep:{label}@{w}", p.evaluate(DEEP))
                            break
                    except Exception:
                        pass
            login(p, furl, "fix46scr")
            if mode == "chrome":
                show(f"home-deep@{w}", p.evaluate(DEEP))
                p.keyboard.press("Control+p"); p.wait_for_timeout(800)
                show(f"palette@{w}", p.evaluate(AUDIT))
                show(f"palette-deep@{w}", p.evaluate(DEEP))
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
                for sel, lab in [("[data-notifications],#notificationsBtn", "notifications"),
                                 ("#profileBtn,[data-profile]", "profile")]:
                    try:
                        el = p.locator(sel).first
                        if el.count() and el.is_visible():
                            el.click(); p.wait_for_timeout(800)
                            show(f"{lab}@{w}", p.evaluate(AUDIT))
                            show(f"{lab}-deep@{w}", p.evaluate(DEEP))
                            p.keyboard.press("Escape"); p.wait_for_timeout(400)
                        else:
                            print(lab, "not found/visible", w, flush=True)
                    except Exception as e:
                        print(lab, "err", str(e)[:90])
            if mode == "dark":
                p.evaluate("""()=>{document.querySelector('[data-theme-toggle]')?.click();}""")
                p.wait_for_timeout(600)
            print("THEME", p.evaluate("()=>document.documentElement.getAttribute('data-theme')"), flush=True)
            show(f"home@{w}", p.evaluate(DEEP if mode in ("deep","seed") else AUDIT))
            if mode == "settings":
                if open_tool(p, "settings.models"):
                    cats = p.evaluate("""()=>[...document.querySelectorAll(
                      '[data-settings-cat],[data-cat]')].filter(e=>e.checkVisibility())
                      .map(e=>e.dataset.settingsCat||e.dataset.cat).slice(0,30)""")
                    print("CATS", w, cats, flush=True)
                    show(f"settings@{w}", p.evaluate(AUDIT))
                    for cat in cats:
                        try:
                            p.evaluate("""(cat)=>{document.querySelector(
                              `[data-settings-cat="${cat}"],[data-cat="${cat}"]`)?.click();}""", cat)
                            p.wait_for_timeout(900)
                            show(f"settings:{cat}@{w}", p.evaluate(AUDIT))
                        except Exception as e:
                            print("cat err", cat, str(e)[:100])
                c.close(); continue
            if mode == "seed":
                seeded = p.evaluate(r"""async () => {
                  const base=localStorage.getItem('sangam-api-base');
                  const tok=localStorage.getItem('sangam-access-token')||'';
                  const csrf=document.cookie.split('; ').find(r=>r.startsWith('sangam_csrf='))?.split('=')[1]||'';
                  const H={'Content-Type':'application/json',...(tok?{Authorization:'Bearer '+tok}:{}),...(csrf?{'X-CSRF-Token':csrf}:{})};
                  const long='A very long name that a real user might type without stopping at all for the college demo day';
                  const unbroken='Supercalifragilisticexpialidocious'.repeat(3);
                  let n=0; const key=()=>'f46-'+(++n)+'-'+Date.now();
                  const tries=[
                    ['/notebooks',{name:long,description:'Notes '.repeat(40),idempotency_key:key()}],
                    ['/notebooks',{name:unbroken,description:'x',idempotency_key:key()}],
                    ['/projects',{name:long,instructions:'Do '.repeat(60),idempotency_key:key()}],
                    ['/projects',{name:unbroken+' project',idempotency_key:key()}],
                    ['/prompts',{title:long,body:'Write '+'detailed things '.repeat(30),idempotency_key:key()}],
                    ['/agents',{name:long,role:'helper who does many things for the college project demo',idempotency_key:key()}],
                    ['/workflows',{name:long,definition:{nodes:[],edges:[]},trigger:'manual',enabled:false,idempotency_key:key()}],
                    ['/automations',{name:long,trigger:'manual',action:'notify',idempotency_key:key()}],
                  ];
                  const out=[];
                  for(const [path,body] of tries){
                    try{const r=await fetch(base+path,{method:'POST',headers:H,body:JSON.stringify(body)});
                      out.push(path+' '+r.status+' '+(await r.text()).slice(0,90));}
                    catch(e){out.push(path+' ERR');}
                  }
                  return out;}""")
                print("SEEDED", json.dumps(seeded, indent=1), flush=True)
            for tool in tools:
                try:
                    if open_tool(p, tool):
                        show(f"{tool}@{w}", p.evaluate(DEEP if mode in ("deep","seed") else AUDIT))
                        if mode == "focuswalk":
                            p.evaluate("""()=>{const e=document.querySelector(
                              '#toolViewBody button,#toolViewBody input,#toolViewBody select,#toolViewBody a[href]');
                              e?.focus();}""")
                            seq = []
                            for _ in range(60):
                                p.keyboard.press("Tab"); p.wait_for_timeout(60)
                                seq.append(p.evaluate("""()=>{
                                  const e=document.activeElement;
                                  if(!e||e===document.body)return null;
                                  const r=e.getBoundingClientRect();
                                  const name=(e.getAttribute('aria-label')||e.innerText||e.placeholder||e.title||'').trim().slice(0,28);
                                  return {n:name,x:Math.round(r.left),y:Math.round(r.top+scrollY),
                                    inTool:!!e.closest('#toolViewBody'),
                                    off:r.right<0||r.left>innerWidth||r.bottom<0};}"""))
                            seq = [s for s in seq if s]
                            jumps = []
                            for a, b in zip(seq, seq[1:]):
                                if a["inTool"] and b["inTool"] and b["y"] < a["y"] - 320:
                                    jumps.append(f'"{a["n"]}" y{a["y"]} -> "{b["n"]}" y{b["y"]}')
                            off = [s["n"] for s in seq if s["off"]]
                            print(f"\n== focuswalk:{tool}@{w} stops={len(seq)} "
                                  f"jumps={json.dumps(jumps)} offscreen={json.dumps(off)}", flush=True)
                        if mode == "interact":
                            labels = p.evaluate("""()=>[...document.querySelectorAll(
                              '#toolViewBody button[aria-expanded="false"],#toolViewBody summary')]
                              .filter(e=>e.checkVisibility()).slice(0,6)
                              .map(e=>(e.getAttribute('aria-label')||e.innerText||'').trim().slice(0,36))""")
                            for i, lab in enumerate(labels):
                                try:
                                    p.evaluate("""(i)=>{const els=[...document.querySelectorAll(
                                      '#toolViewBody button[aria-expanded="false"],#toolViewBody summary')]
                                      .filter(e=>e.checkVisibility()); els[i]?.click();}""", i)
                                    p.wait_for_timeout(600)
                                    show(f"{tool}:open[{lab}]@{w}", p.evaluate(AUDIT))
                                    p.keyboard.press("Escape"); p.wait_for_timeout(200)
                                except Exception as e:
                                    print("open err", tool, lab, str(e)[:90])
                except Exception as e:
                    print("err", tool, w, str(e)[:130], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run
    harness.main()
