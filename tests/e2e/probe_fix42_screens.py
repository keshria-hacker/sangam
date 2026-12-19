"""FIX42-D probe: screens/content/buttons/a11y, premium nothing-random.
New angles vs fix41: sibling-row button height/radius/font mismatch,
duplicate + vague action labels, destructive-vs-primary hierarchy,
filled-primary count, target size + adjacent spacing, real text and
placeholder contrast (effective background), clipped text without a
name twin, viewport overflow, ALL-CAPS/jargon copy, heading order,
inputmode/autocomplete/spellcheck, new-tab link warning, cursor-pointer
non-interactive, focus order vs visual order, above-fold density,
disabled-without-reason, icon-only tooltip.
Desktop 1440 + phone 390, all tools (chat noted only, batch A owns it).
Run: TMPDIR=/dev/shm/s42d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix42_screens.py
Env: F42_ONLY=tool,tool F42_W=390,1440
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
 const out={};
 const add=(k,v)=>{if(v.length)out[k]=[...new Set(v)].slice(0,12);};
 const btns=[...scope.querySelectorAll('button,a[href],[role=button],summary')].filter(vis);
 const W=innerWidth;

 // 1. sibling rows: buttons sharing a parent, heights/radius/font differ
 const rows=[];
 const byParent=new Map();
 for(const b of btns){const p=b.parentElement; if(!p)continue;
   if(!byParent.has(p))byParent.set(p,[]); byParent.get(p).push(b);}
 for(const [p,els] of byParent){
   if(els.length<2)continue;
   // only same visual row (tops within 6px of first)
   const t0=els[0].getBoundingClientRect().top;
   const row=els.filter(e=>Math.abs(e.getBoundingClientRect().top-t0)<6);
   if(row.length<2)continue;
   const hs=row.map(e=>Math.round(e.getBoundingClientRect().height));
   if(Math.max(...hs)-Math.min(...hs)>3)
     rows.push('heights '+hs.join('/')+' "'+row.map(e=>name(e).slice(0,18)).join(' | ')+'"');
   const rad=row.map(e=>getComputedStyle(e).borderTopLeftRadius);
   if(new Set(rad).size>1 && row.every(e=>name(e).length>1))
     rows.push('radius '+rad.join('/')+' "'+row.map(e=>name(e).slice(0,18)).join(' | ')+'"');
   const fs=row.map(e=>getComputedStyle(e).fontSize);
   if(new Set(fs).size>1 && row.every(e=>name(e).length>1))
     rows.push('font '+fs.join('/')+' "'+row.map(e=>name(e).slice(0,18)).join(' | ')+'"');
 }
 add('siblingMismatch',rows);

 // 2. duplicate visible action labels (same words, different controls)
 const counts={};
 for(const b of btns){const t=(b.innerText||'').trim().replace(/\s+/g,' ');
   if(t.length>=3&&t.length<=40)counts[t]=(counts[t]||0)+1;}
 add('dupLabels',Object.entries(counts).filter(([,n])=>n>1)
   .map(([t,n])=>'"'+t+'" x'+n));

 // 3. vague labels
 const vague=[];
 for(const b of btns){const t=(b.innerText||'').trim();
   if(/^(ok|yes|no|submit|go|done|more|apply|click here|here|continue|proceed|confirm)$/i.test(t)
      && !b.getAttribute('aria-label'))
     vague.push('"'+t+'" .'+(b.className||'').toString().slice(0,26));}
 add('vagueLabels',vague);

 // 4/5. hierarchy: filled buttons (bg not transparent, saturated/dark)
 const parse=c=>{const m=c.match(/rgba?\(([^)]+)\)/);if(!m)return null;
   const p=m[1].split(',').map(Number);return{r:p[0],g:p[1],b:p[2],a:p[3]===undefined?1:p[3]};};
 const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b);};
 const filled=btns.filter(b=>{const bg=parse(getComputedStyle(b).backgroundColor);
   return bg&&bg.a>0.85&&lum(bg)<0.35&&name(b).length>1;});
 const hier=[];
 if(filled.length>2)hier.push(filled.length+' filled-dark buttons: '
   +filled.slice(0,6).map(b=>'"'+name(b).slice(0,22)+'"').join(' '));
 for(const b of btns){const t=name(b);
   if(/\b(delete|remove|clear all|erase|discard|reset)\b/i.test(t)){
     const s=getComputedStyle(b),bg=parse(s.backgroundColor),fg=parse(s.color);
     const dangerCls=/danger|destructive/.test((b.className||'').toString());
     const reddish=c=>c&&c.r>c.g+40&&c.r>c.b+40;
     if(!dangerCls&&!reddish(bg)&&!reddish(fg))
       hier.push('destructive plain "'+t.slice(0,34)+'" bg='+s.backgroundColor+' fg='+s.color);
     if(bg&&bg.a>0.85&&lum(bg)<0.2&&!reddish(bg))
       hier.push('destructive looks primary "'+t.slice(0,34)+'"');
   }}
 add('hierarchy',hier);

 // 6. target size + spacing (mobile 44 / desktop 32 height guide)
 const minH=W<500?44:32, targets=[];
 const inter=[...scope.querySelectorAll('button,a[href],input,select,textarea,[role=button],[tabindex]')]
   .filter(e=>vis(e)&&e.tabIndex>=0&&!e.disabled);
 for(const e of inter){const r=e.getBoundingClientRect();
   if(r.height<minH-0.5||r.width<24)
     targets.push(Math.round(r.width)+'x'+Math.round(r.height)+' "'+name(e).slice(0,28)+'" .'+(e.className||'').toString().slice(0,22));}
 add('smallTargets',targets);
 const gaps=[];
 const sorted=[...inter].sort((a,b)=>{const ra=a.getBoundingClientRect(),rb=b.getBoundingClientRect();
   return ra.top-rb.top||ra.left-rb.left;});
 for(let i=0;i<sorted.length;i++)for(let j=i+1;j<Math.min(i+8,sorted.length);j++){
   const a=sorted[i].getBoundingClientRect(),b=sorted[j].getBoundingClientRect();
   const dx=Math.max(b.left-a.right,a.left-b.right);
   const dy=Math.max(b.top-a.bottom,a.top-b.bottom);
   const sameRow=Math.abs(a.top-b.top)<Math.min(a.height,b.height);
   const sameCol=Math.abs(a.left-b.left)<Math.min(a.width,b.width);
   if(sameRow&&dx>=0&&dx<4)gaps.push('h-gap '+dx.toFixed(1)+' "'+name(sorted[i]).slice(0,18)+'"~"'+name(sorted[j]).slice(0,18)+'"');
   if(sameCol&&dy>=0&&dy<4)gaps.push('v-gap '+dy.toFixed(1)+' "'+name(sorted[i]).slice(0,18)+'"~"'+name(sorted[j]).slice(0,18)+'"');
 }
 add('tightGaps',gaps);

 // 7. real contrast: leaf text vs effective bg; placeholder
 const effBg=el=>{let n=el,acc=null;
   while(n&&n!==document.documentElement){
     const c=parse(getComputedStyle(n).backgroundColor);
     if(c&&c.a>0){if(!acc)acc={...c};
       else{acc={r:acc.r*acc.a+c.r*(1-acc.a),g:acc.g*acc.a+c.g*(1-acc.a),
                 b:acc.b*acc.a+c.b*(1-acc.a),a:acc.a+c.a*(1-acc.a)};}
       if(acc.a>=0.99)return acc;}
     n=n.parentElement;}
   return acc&&acc.a>0?{r:acc.r*acc.a+255*(1-acc.a),g:acc.g*acc.a+255*(1-acc.a),b:acc.b*acc.a+255*(1-acc.a),a:1}
                        :{r:255,g:255,b:255,a:1};};
 const ratio=(fg,bg)=>{const L1=lum(fg),L2=lum(bg);
   return (Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);};
 const contrast=[];
 const walker=document.createTreeWalker(scope,NodeFilter.SHOW_TEXT);
 let node; const seen=new Set();
 while(node=walker.nextNode()){
   const t=node.textContent.trim(); if(t.length<3)continue;
   const p=node.parentElement;
   if(!p||!vis(p)||seen.has(p))continue; seen.add(p);
   if(p.closest('code,pre,script,style,option,[disabled]'))continue;
   const s=getComputedStyle(p);
   if(p.disabled)continue;
   let fg=parse(s.color); if(!fg)continue;
   const op=parseFloat(s.opacity);
   const bg=effBg(p);
   if(op<1)fg={r:fg.r*op+bg.r*(1-op),g:fg.g*op+bg.g*(1-op),b:fg.b*op+bg.b*(1-op),a:1};
   const size=parseFloat(s.fontSize), bold=parseInt(s.fontWeight)>=700;
   const need=(size>=24||(size>=18.66&&bold))?3:4.5;
   const r=ratio(fg,bg);
   if(r<need)contrast.push(r.toFixed(2)+':1 need '+need+' '+size+'px "'+t.slice(0,40)+'" fg='+s.color);
   if(contrast.length>14)break;
 }
 for(const e of scope.querySelectorAll('input[placeholder],textarea[placeholder]')){
   if(!vis(e))continue;
   try{const s=getComputedStyle(e,'::placeholder');
     const fg=parse(s.color); if(!fg)continue;
     const bg=effBg(e); const r=ratio(fg,bg);
     if(r<4.5)contrast.push('placeholder '+r.toFixed(2)+':1 "'+e.placeholder.slice(0,36)+'"');
   }catch(err){}
 }
 add('contrast',contrast);

 // 8. clipped / truncated without title or aria-label twin
 const clip=[];
 for(const e of scope.querySelectorAll('button,a,span,div,p,li,td,th,h2,h3,h4,label')){
   if(!vis(e)||e.children.length>2)continue;
   const t=(e.innerText||'').trim(); if(t.length<6)continue;
   const s=getComputedStyle(e);
   const truncX=e.scrollWidth>e.clientWidth+2&&(s.overflowX==='hidden'||s.textOverflow==='ellipsis');
   const truncY=e.scrollHeight>e.clientHeight+4&&s.overflowY==='hidden'
     &&!e.classList.contains('sr-only');
   if((truncX||truncY)&&!e.title&&!e.getAttribute('aria-label'))
     clip.push((truncX?'x':'y')+' .'+(e.className||'').toString().slice(0,24)+' "'+t.slice(0,44)+'"');
   if(clip.length>10)break;
 }
 add('clippedNoTwin',clip);

 // 9. viewport overflow
 const over=[];
 for(const e of scope.querySelectorAll('*')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.right>W+2||r.left<-2)
     over.push(Math.round(r.left)+'..'+Math.round(r.right)+' .'+(e.className||'').toString().slice(0,26)+' "'+(e.innerText||'').trim().slice(0,26)+'"');
   if(over.length>8)break;
 }
 if(document.documentElement.scrollWidth>W+1)
   over.push('doc scrollW '+document.documentElement.scrollWidth+' > '+W);
 add('overflowX',over);

 // 10. copy: ALL-CAPS leaf, jargon, very long leaf sentence
 const copy=[];
 const jargon=/\b(endpoint|payload|webhook|regex|cron|instantiate|mutex|idempotent|web socket|websocket|api key|bearer|oauth|json schema|yaml|toml|sdk|cli|daemon|kernel|buffer|cache invalidation|latency|throughput|token limit|context window|embedding|vector store|rag|llm|inference)\b/i;
 const w2=document.createTreeWalker(scope,NodeFilter.SHOW_TEXT);
 const seen2=new Set();
 while(node=w2.nextNode()){
   const t=node.textContent.trim(); if(t.length<4)continue;
   const p=node.parentElement; if(!p||!vis(p)||seen2.has(p))continue; seen2.add(p);
   if(p.closest('code,pre,kbd,textarea,input,select,option,script,style'))continue;
   if(t.length>=10&&t===t.toUpperCase()&&/[A-Z]{4,}/.test(t)
      &&getComputedStyle(p).textTransform!=='uppercase')
     copy.push('ALLCAPS "'+t.slice(0,48)+'"');
   const jm=t.match(jargon);
   if(jm)copy.push('jargon:'+jm[0]+' "'+t.slice(0,64)+'"');
   if(copy.length>12)break;
 }
 add('copyPlain',copy);

 // 11. headings
 const heads=[...scope.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis)
   .map(h=>({lv:+h.tagName[1],t:h.innerText.trim()}));
 const headIssues=[];
 let prev=0;
 for(const h of heads){
   if(prev&&h.lv>prev+1)headIssues.push('skip h'+prev+'->h'+h.lv+' "'+h.t.slice(0,34)+'"');
   if(h.t.length>70)headIssues.push('long h'+h.lv+' '+h.t.length+' "'+h.t.slice(0,50)+'"');
   prev=h.lv;}
 const htxt=heads.map(h=>h.t);
 for(const t of new Set(htxt))if(htxt.filter(x=>x===t).length>1&&t)
   headIssues.push('dup heading "'+t.slice(0,40)+'"');
 add('headings',headIssues);

 // 12. input semantics: inputmode/autocomplete/spellcheck
 const inp=[];
 for(const e of scope.querySelectorAll('input,textarea')){
   if(!vis(e))continue;
   const type=(e.getAttribute('type')||'text').toLowerCase();
   const nm=(name(e)+' '+(e.name||'')+' '+(e.id||'')).toLowerCase();
   if(type==='email'&&e.getAttribute('autocomplete')!=='email')
     inp.push('email no autocomplete=email "'+name(e).slice(0,26)+'"');
   if(type==='tel'&&!e.getAttribute('inputmode'))
     inp.push('tel no inputmode "'+name(e).slice(0,26)+'"');
   if(type==='password'&&!e.getAttribute('autocomplete'))
     inp.push('password no autocomplete "'+name(e).slice(0,26)+'"');
   if(type==='text'&&/\b(phone|mobile|otp|pin|amount|price|quantity|age|year)\b/.test(nm)
      &&!e.getAttribute('inputmode'))
     inp.push('numeric-ish text no inputmode "'+name(e).slice(0,30)+'"');
   if(/\b(username|email|url|code|key|password)\b/.test(nm)
      &&e.getAttribute('spellcheck')!=='false'&&type!=='password')
     inp.push('spellcheck on "'+name(e).slice(0,30)+'"');
 }
 add('inputSemantics',inp);

 // 13. links
 const links=[];
 for(const a of scope.querySelectorAll('a[href]')){
   if(!vis(a))continue; const t=(a.innerText||'').trim();
   if(a.target==='_blank'&&!/new tab|opens/i.test(name(a)))
     links.push('new-tab no warning "'+t.slice(0,34)+'"');
   if(/^(here|click here|link|this|more|read more)$/i.test(t))
     links.push('generic link "'+t+'"');
 }
 add('links',links);

 // 14. cursor:pointer but not interactive / positive tabindex
 const ptr=[];
 for(const e of scope.querySelectorAll('div,span,li,p,img')){
   if(!vis(e))continue;
   if(getComputedStyle(e).cursor==='pointer'&&e.tabIndex<0
      &&!e.closest('button,a,[role=button],summary,label'))
     ptr.push(e.tagName+'.'+(e.className||'').toString().slice(0,26)+' "'+(e.innerText||'').trim().slice(0,32)+'"');
   if(ptr.length>8)break;
 }
 for(const e of scope.querySelectorAll('[tabindex]'))
   if(vis(e)&&e.tabIndex>0)ptr.push('tabindex='+e.tabIndex+' "'+name(e).slice(0,28)+'"');
 add('pointerNotInteractive',ptr);

 // 15. focus order vs visual order (DOM tabbables)
 const tabs=inter.filter(e=>e.getBoundingClientRect().height>0);
 let jumps=0; const jumpEx=[];
 for(let i=1;i<tabs.length;i++){
   const a=tabs[i-1].getBoundingClientRect(),b=tabs[i].getBoundingClientRect();
   if(b.top<a.top-120){jumps++;
     if(jumpEx.length<5)jumpEx.push('"'+name(tabs[i-1]).slice(0,20)+'" y'+Math.round(a.top)
       +' -> "'+name(tabs[i]).slice(0,20)+'" y'+Math.round(b.top));}
 }
 if(jumps>2)add('focusJumps',[jumps+' backward jumps: '+jumpEx.join(' ; ')]);

 // 16. disabled without reason; icon-only without tooltip
 const dis=[];
 for(const b of scope.querySelectorAll('button[disabled],input[disabled],select[disabled]')){
   if(!vis(b))continue;
   if(!b.title&&!b.getAttribute('aria-describedby')&&!b.getAttribute('aria-label')?.includes('—'))
     dis.push('disabled no reason "'+name(b).slice(0,34)+'"');
 }
 for(const b of btns){
   const t=(b.innerText||'').trim();
   if(!t&&b.getAttribute('aria-label')&&!b.title)
     dis.push('icon-only no tooltip "'+b.getAttribute('aria-label').slice(0,34)+'"');
 }
 add('disabledIcon',dis);

 // 17. density above fold
 const foldBtns=btns.filter(b=>b.getBoundingClientRect().top<innerHeight).length;
 const foldInputs=[...scope.querySelectorAll('input,select,textarea')]
   .filter(e=>vis(e)&&e.getBoundingClientRect().top<innerHeight).length;
 out._density={btnsAboveFold:foldBtns,inputsAboveFold:foldInputs,
   btnsTotal:btns.length,filled:filled.length,heads:heads.slice(0,4).map(h=>'h'+h.lv+':'+h.t.slice(0,30))};
 return out;
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix42scr", "password": "Probe-Test-Password-123"})
    only = os.environ.get("F42_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    widths = [int(w) for w in os.environ.get("F42_W", "1440,390").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w in widths:
            c = browser.new_context(viewport={"width": w, "height": 900},
                                    has_touch=w < 500, is_mobile=w < 500,
                                    service_workers="block")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, user="fix42scr")
            print(f"\n### W={w} chat {json.dumps(p.evaluate(AUDIT))}", flush=True)
            for tool in tools:
                try:
                    if open_tool(p, tool):
                        r = p.evaluate(AUDIT)
                        print(f"== {w} {tool} {json.dumps(r)}", flush=True)
                except Exception as e:
                    print("err", w, tool, str(e)[:160], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
