"""FIX43-C probe: screens/content/buttons/a11y premium, fresh angles.
Label-in-name, nested interactives, aria-hidden focusable, invalid ARIA
values, duplicate ids in open states, input type/inputmode/autocomplete
mismatch, non-text (field border/icon) contrast, scroll-region keyboard
access, table semantics, empty headings/links, link hygiene, ragged
left edges / card-row height variance, text measure, 320/768 reflow,
dark subset, settings categories. Chat noted only (batch A).
Run: TMPDIR=/dev/shm/s43c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix43_screens.py
Env: F43_ONLY=tool,.. F43_W=1440,390,320 F43_MODE=tools|settings|dark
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
 const out={overflow:document.documentElement.scrollWidth-innerWidth};
 const add=(k,v)=>{v=[...new Set(v)]; if(v.length)out[k]=v.slice(0,12);};
 const inter=[...scope.querySelectorAll('button,a[href],[role=button],summary,input,select,textarea,[tabindex]')].filter(vis);

 // 1. label-in-name: visible words not contained in aria-label (WCAG 2.5.3)
 const lin=[];
 for(const b of scope.querySelectorAll('button,a[href],[role=button]')){
   if(!vis(b))continue;
   const al=(b.getAttribute('aria-label')||'').trim();
   const vis_t=(b.innerText||'').trim().replace(/\s+/g,' ');
   if(al&&vis_t.length>=2&&vis_t.length<=60
      &&!al.toLowerCase().includes(vis_t.toLowerCase()))
     lin.push('vis "'+vis_t.slice(0,30)+'" vs aria "'+al.slice(0,44)+'"');
 }
 add('labelInName',lin);

 // 2. nested interactives + aria-hidden focusable + empty names
 const nested=[],hiddenFoc=[],emptyName=[];
 for(const b of inter){
   if(/^(BUTTON|A|SUMMARY)$/.test(b.tagName)||b.getAttribute('role')==='button'){
   if(b.querySelector&&b.querySelector('button,a[href],input,select,textarea,[tabindex]'))
     nested.push(b.tagName+' "'+name(b).slice(0,30)+'" > '+b.querySelector('button,a[href],input').tagName);}
   if(b.closest('[aria-hidden="true"]')&&b.tabIndex>=0&&!b.disabled)
     hiddenFoc.push(b.tagName+' "'+name(b).slice(0,30)+'"');
   if(/^(BUTTON|A)$/.test(b.tagName)&&!name(b)&&!b.querySelector('img[alt]:not([alt=""])'))
     emptyName.push(b.tagName+'.'+(b.className||'').toString().slice(0,30));
 }
 add('nestedInteractive',nested); add('ariaHiddenFocusable',hiddenFoc);
 add('emptyName',emptyName);

 // 3. invalid ARIA values / redundant roles / pressed-selected misuse
 const badAria=[];
 for(const e of scope.querySelectorAll('[aria-expanded],[aria-pressed],[aria-checked],[aria-selected],[aria-hidden],[aria-disabled],[aria-current],[role]')){
   if(!vis(e)&&!e.closest('[aria-hidden="true"]'))continue;
   for(const a of ['aria-expanded','aria-pressed','aria-checked','aria-selected','aria-hidden','aria-disabled']){
     const v=e.getAttribute(a);
     if(v!==null&&!['true','false','mixed','undefined'].includes(v))
       badAria.push(a+'="'+v+'" "'+name(e).slice(0,26)+'"');
   }
   const cur=e.getAttribute('aria-current');
   if(cur!==null&&!['true','false','page','step','location','date','time'].includes(cur))
     badAria.push('aria-current="'+cur+'" "'+name(e).slice(0,26)+'"');
   const role=e.getAttribute('role');
   if(role==='button'&&e.tagName==='BUTTON')badAria.push('redundant role=button "'+name(e).slice(0,26)+'"');
   if(role==='tab'&&!e.closest('[role=tablist]'))badAria.push('tab outside tablist "'+name(e).slice(0,26)+'"');
   if(e.hasAttribute('aria-selected')&&role!=='tab'&&role!=='option'&&role!=='row'&&role!=='gridcell')
     badAria.push('aria-selected on '+(role||e.tagName)+' "'+name(e).slice(0,26)+'"');
   if(e.hasAttribute('aria-pressed')&&e.tagName==='A')badAria.push('aria-pressed on link "'+name(e).slice(0,26)+'"');
 }
 add('badAria',badAria);

 // 4. duplicate ids (visible) + broken refs in this state
 const ids={},dup=[];
 for(const e of document.querySelectorAll('[id]')){
   if(ids[e.id]&&vis(e))dup.push(e.id); ids[e.id]=1;}
 add('dupIds',dup);
 const broken=[];
 for(const e of scope.querySelectorAll('[aria-labelledby],[aria-describedby],[aria-controls],[aria-owns],[aria-activedescendant]')){
   if(!vis(e))continue;
   for(const a of ['aria-labelledby','aria-describedby','aria-controls','aria-owns','aria-activedescendant']){
     const v=e.getAttribute(a); if(!v)continue;
     for(const id of v.split(/\s+/)) if(id&&!document.getElementById(id))
       broken.push(a+'->'+id+' "'+name(e).slice(0,24)+'"');
   }}
 add('brokenRef',broken);

 // 5. input semantics: type vs purpose, autocomplete tokens, spellcheck on code/key
 const VALID_AC=new Set(('name honorific-prefix given-name additional-name family-name honorific-suffix nickname username new-password current-password one-time-code organization-title organization street-address address-line1 address-line2 address-line3 address-level1 address-level2 address-level3 address-level4 country country-name postal-code cc-name cc-given-name cc-additional-name cc-family-name cc-number cc-exp cc-exp-month cc-exp-year cc-csc cc-type transaction-currency transaction-amount language bday bday-day bday-month bday-year sex url photo tel tel-country-code tel-national tel-area-code tel-local tel-extension email impp on off').split(' '));
 const inputSem=[];
 for(const e of scope.querySelectorAll('input,textarea')){
   if(!vis(e))continue;
   const t=(e.getAttribute('type')||'text').toLowerCase();
   const hint=(name(e)+' '+(e.placeholder||'')+' '+(e.id||'')+' '+(e.name||'')).toLowerCase();
   if(/\b(email|e-mail)\b/.test(hint)&&t==='text'&&e.tagName==='INPUT')
     inputSem.push('email as text "'+name(e).slice(0,30)+'"');
   if(/\b(phone|mobile|telephone)\b/.test(hint)&&t==='text'&&e.tagName==='INPUT')
     inputSem.push('phone as text "'+name(e).slice(0,30)+'"');
   if(/\b(web address|website|url)\b/.test(hint)&&t==='text'&&e.tagName==='INPUT'&&!/search|name|title/.test(hint))
     inputSem.push('url as text "'+name(e).slice(0,30)+'"');
   if(/\b(password|passphrase)\b/.test(hint)&&t==='text')
     inputSem.push('password as text "'+name(e).slice(0,30)+'"');
   const ac=e.getAttribute('autocomplete');
   if(ac){for(const tok of ac.toLowerCase().split(/\s+/))
     if(!VALID_AC.has(tok)&&!/^section-|^(shipping|billing|home|work|mobile|fax|pager)$/.test(tok))
       inputSem.push('bad autocomplete "'+ac+'" "'+name(e).slice(0,24)+'"');}
   if(/(api.?key|access token|secret key|\bjson\b|\bsql\b|regex|shell command|code to)/.test(hint)
      &&e.getAttribute('spellcheck')!=='false'&&e.tagName!=='INPUT')
     inputSem.push('spellcheck on code/key "'+name(e).slice(0,30)+'"');
   if(t==='number'&&e.getAttribute('inputmode')===null&&/pin|code|otp/.test(hint))
     inputSem.push('number for code "'+name(e).slice(0,26)+'"');
 }
 add('inputSemantics',inputSem);

 // 6. non-text contrast: field borders vs adjacent bg (need 3:1), icon glyphs
 const parse=c=>{const m=(c||'').match(/rgba?\(([^)]+)\)/);if(!m)return null;
   const p=m[1].split(',').map(Number);return{r:p[0],g:p[1],b:p[2],a:p[3]===undefined?1:p[3]};};
 const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b);};
 const ratio=(x,y)=>{const a=lum(x),b=lum(y);return (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05);};
 const effBg=el=>{let n=el.parentElement,acc=null;
   while(n&&n!==document.documentElement){
     const c=parse(getComputedStyle(n).backgroundColor);
     if(c&&c.a>0){if(!acc)acc={...c};
       else acc={r:acc.r*acc.a+c.r*(1-acc.a),g:acc.g*acc.a+c.g*(1-acc.a),
                 b:acc.b*acc.a+c.b*(1-acc.a),a:acc.a+c.a*(1-acc.a)};
       if(acc.a>=0.99)return acc;}
     n=n.parentElement;}
   return acc?{r:acc.r*acc.a+255*(1-acc.a),g:acc.g*acc.a+255*(1-acc.a),b:acc.b*acc.a+255*(1-acc.a),a:1}
             :{r:255,g:255,b:255,a:1};};
 const borderC=[];
 for(const e of scope.querySelectorAll('input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=color]):not([type=file]),select,textarea')){
   if(!vis(e)||e.disabled)continue;
   const s=getComputedStyle(e);
   const bw=parseFloat(s.borderTopWidth);
   const bc=parse(s.borderTopColor);
   if(!bc||bw===0){borderC.push('no border "'+name(e).slice(0,28)+'"');continue;}
   const bg=effBg(e);
   const mixed={r:bc.r*bc.a+bg.r*(1-bc.a),g:bc.g*bc.a+bg.g*(1-bc.a),b:bc.b*bc.a+bg.b*(1-bc.a)};
   const own=parse(s.backgroundColor);
   const inner=(own&&own.a>0.5)?own:bg;
   const r=Math.min(ratio(mixed,bg),ratio(mixed,inner));
   if(r<3)borderC.push(r.toFixed(2)+':1 "'+name(e).slice(0,28)+'" border='+s.borderTopColor);
 }
 add('fieldBorderContrast',borderC);

 // 7. scroll regions: overflow auto/scroll, scrollable, no tabindex/label
 const scrollReg=[];
 for(const e of scope.querySelectorAll('div,section,ul,ol,pre,table')){
   if(!vis(e))continue;
   const s=getComputedStyle(e);
   const sx=['auto','scroll'].includes(s.overflowX)&&e.scrollWidth>e.clientWidth+8;
   const sy=['auto','scroll'].includes(s.overflowY)&&e.scrollHeight>e.clientHeight+8;
   if((sx||sy)&&e.tabIndex<0&&!e.querySelector('button,a[href],input,select,textarea,[tabindex]'))
     scrollReg.push((sx?'x':'y')+' .'+(e.className||'').toString().slice(0,34)
       +' '+e.scrollWidth+'/'+e.clientWidth+' "'+(e.innerText||'').trim().slice(0,26)+'"');
 }
 add('scrollRegionNoKeyboard',scrollReg);

 // 8. tables: th without scope, no caption/aria-label, layout tables
 const tables=[];
 for(const t of scope.querySelectorAll('table')){
   if(!vis(t))continue;
   const ths=[...t.querySelectorAll('th')];
   if(ths.length&&ths.some(th=>!th.getAttribute('scope')))
     tables.push('th no scope x'+ths.filter(th=>!th.getAttribute('scope')).length
       +' "'+(t.innerText||'').trim().slice(0,30)+'"');
   if(!t.querySelector('caption')&&!t.getAttribute('aria-label')&&!t.getAttribute('aria-labelledby'))
     tables.push('no caption/name "'+(t.innerText||'').trim().slice(0,30)+'"');
 }
 add('tableSemantics',tables);

 // 9. empty headings, duplicate heading text, link hygiene
 const heads=[...scope.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis);
 add('emptyHeading',heads.filter(h=>!h.innerText.trim())
   .map(h=>h.tagName+'.'+(h.className||'').toString().slice(0,30)));
 const hc={}; for(const h of heads){const t=h.innerText.trim(); if(t)hc[t]=(hc[t]||0)+1;}
 add('dupHeading',Object.entries(hc).filter(([,n])=>n>1).map(([t,n])=>'"'+t.slice(0,36)+'" x'+n));
 const links=[];
 for(const a of scope.querySelectorAll('a[href]')){
   if(!vis(a))continue;
   const href=a.getAttribute('href')||'';
   if(href==='#'||href.toLowerCase().startsWith('javascript:'))
     links.push('href='+href.slice(0,24)+' "'+name(a).slice(0,28)+'"');
   if(a.target==='_blank'&&!/noopener|noreferrer/.test(a.rel||''))
     links.push('_blank no rel "'+name(a).slice(0,28)+'"');
   if(a.target==='_blank'&&!/new (tab|window)|opens/i.test(name(a)+' '+(a.title||'')))
     links.push('_blank no warning "'+name(a).slice(0,28)+'"');
 }
 add('linkHygiene',links);

 // 10. placement: ragged left edges of top-level panels; card-row heights
 const panels=[...scope.querySelectorAll(':scope > *, :scope > * > section, :scope > * > .sg-panel, :scope > * > .hub-panel')]
   .filter(vis).filter(e=>e.getBoundingClientRect().width>innerWidth*0.4);
 const lefts=[...new Set(panels.map(e=>Math.round(e.getBoundingClientRect().left)))].sort((a,b)=>a-b);
 if(lefts.length>2&&lefts[lefts.length-1]-lefts[0]>24)
   out.raggedLeftEdges=lefts.join('/');
 const cardRows=[];
 const cards=[...scope.querySelectorAll('.lib-card,.sg-card,.hub-card')].filter(vis);
 const byTop={};
 for(const c of cards){const r=c.getBoundingClientRect();
   const k=Math.round(r.top/8)*8; (byTop[k]=byTop[k]||[]).push(Math.round(r.height));}
 for(const [k,hs] of Object.entries(byTop))
   if(hs.length>=3&&Math.max(...hs)-Math.min(...hs)>48)
     cardRows.push('row@'+k+' heights '+hs.join('/'));
 add('cardRowHeightVariance',cardRows);

 // 11. text measure: long paragraphs wider than ~85ch; centred body text
 const measure=[];
 for(const p of scope.querySelectorAll('p,li')){
   if(!vis(p))continue;
   const t=(p.innerText||'').trim(); if(t.length<220)continue;
   const s=getComputedStyle(p), fs=parseFloat(s.fontSize);
   const ch=p.getBoundingClientRect().width/(fs*0.5);
   if(ch>95)measure.push(Math.round(ch)+'ch "'+t.slice(0,36)+'"');
   if(s.textAlign==='center'&&t.length>120)measure.push('centred long text "'+t.slice(0,36)+'"');
 }
 add('textMeasure',measure);

 // 12. disabled without reason nearby (title/describedby/hint in parent)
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

 // 13. targets (task: 40 desktop / 44 phone) excluding inline-in-text links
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

 // 14. jargon / ALL-CAPS visible copy (leaf text)
 const jargon=[];
 const JARGON=/\b(endpoint|payload|webhook|latency|throughput|idempotent|mutex|daemon|runtime|bootstrap|middleware|schema|serialization|tokenizer|inference|quantiz\w+|embedding|vector store|RAG|LLM|API key|OAuth|JWT|CORS|CRUD|regex|YAML|JSON|SDK|CLI|env var\w*)\b/;
 for(const e of scope.querySelectorAll('p,span,li,label,button,h2,h3,h4,small,td,div')){
   if(!vis(e)||e.children.length)continue;
   const t=(e.innerText||'').trim(); if(t.length<4||t.length>160)continue;
   if(e.closest('code,pre,[class*=dev],[class*=advanced],details'))continue;
   const m=t.match(JARGON);
   if(m&&!/\(.*\)/.test(t))jargon.push(m[0]+' in "'+t.slice(0,52)+'"');
   if(t.length>=14&&t===t.toUpperCase()&&/[A-Z]{4}/.test(t)&&getComputedStyle(e).textTransform!=='uppercase')
     jargon.push('ALL-CAPS "'+t.slice(0,44)+'"');
 }
 add('jargonCopy',jargon);
 return out;
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    print(f"\n== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix43scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F43_MODE", "tools")
    only = os.environ.get("F43_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    widths = [int(x) for x in os.environ.get("F43_W", "1440,390").split(",")]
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
        if mode == "settings":
            for w in widths:
                c = ctx(w, 900); p = c.new_page(); p.set_default_timeout(9000)
                login(p, furl, "fix43scr")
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
        else:
            for w in widths:
                c = ctx(w, 900 if w > 500 else 844,
                        **({"color_scheme": "dark"} if mode == "dark" else {}))
                p = c.new_page(); p.set_default_timeout(9000)
                login(p, furl, "fix43scr")
                if mode == "dark":
                    p.evaluate("""()=>{document.documentElement.dataset.theme='dark';
                      localStorage.setItem('sangam-theme','dark');}""")
                    p.wait_for_timeout(600)
                show(f"home@{w}", p.evaluate(AUDIT))
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            show(f"{tool}@{w}", p.evaluate(AUDIT))
                    except Exception as e:
                        print("err", tool, w, str(e)[:140], flush=True)
                c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run
    harness.main()
