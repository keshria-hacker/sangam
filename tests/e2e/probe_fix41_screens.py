"""FIX41-D probe: screens/content/buttons/a11y, new angles vs fix40.
Angles: aria-label on generic/focusable-generic (name ignored),
invalid aria state values, details/summary structure, radio/checkbox
grouping (fieldset/legend), select option sanity, number/date/time/
color/file input semantics, pointer-only instruction copy (click/
hover/right-click/double-click/drag without keyboard twin named),
exclamation/Oops copy, user-select:none on text, icon-text vertical
alignment in buttons, focus outline presence (programmatic focus),
accesskey duplicates, abbr/time/video/audio/canvas semantics,
aria-busy/loading names. Desktop 1440 + phone 390, all tools + chat.
Run: TMPDIR=/dev/shm/s41d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix41_screens.py
Env: F41_ONLY=tool,tool F41_W=390,1440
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
   return (el.innerText||el.value||el.title||'').trim().replace(/\s+/g,' ');};
 const out={};
 const add=(k,v)=>{if(v.length)out[k]=[...new Set(v)].slice(0,10);};
 // 1. aria-label on generic elements (name prohibited/ignored by AT)
 const generic=[];
 for(const e of scope.querySelectorAll('[aria-label]')){
   if(!vis(e))continue;
   const role=e.getAttribute('role');
   const native=['BUTTON','A','INPUT','SELECT','TEXTAREA','IMG','NAV','MAIN','ASIDE','HEADER','FOOTER','SECTION','FORM','TABLE','UL','OL','LI','H1','H2','H3','H4','H5','H6','PROGRESS','METER','OUTPUT','DETAILS','SUMMARY','DIALOG','FIELDSET','FIGURE'].includes(e.tagName);
   if(!role&&!native)generic.push(e.tagName+'.'+(e.className||'').toString().slice(0,28)
     +(e.tabIndex>=0?' FOCUSABLE':'')+' "'+e.getAttribute('aria-label').slice(0,44)+'"');
   else if(!role&&e.tagName==='LI'&&e.tabIndex>=0)
     generic.push('LI focusable no role "'+e.getAttribute('aria-label').slice(0,44)+'"');
   else if(!role&&['SECTION','FORM'].includes(e.tagName)){} // named section/form = landmark, ok
 }
 add('ariaLabelGeneric',generic);
 // 2. invalid aria state values
 const badVal=[];
 const allowed={'aria-expanded':['true','false'],'aria-pressed':['true','false','mixed'],
  'aria-selected':['true','false'],'aria-checked':['true','false','mixed'],
  'aria-hidden':['true','false'],'aria-live':['off','polite','assertive'],
  'aria-current':['true','false','page','step','location','date','time'],
  'aria-haspopup':['true','false','menu','listbox','tree','grid','dialog'],
  'aria-orientation':['horizontal','vertical','undefined'],
  'aria-invalid':['true','false','grammar','spelling'],
  'aria-required':['true','false'],'aria-disabled':['true','false'],
  'aria-readonly':['true','false'],'aria-multiselectable':['true','false'],
  'aria-sort':['ascending','descending','none','other']};
 for(const [attr,ok] of Object.entries(allowed)){
   for(const e of scope.querySelectorAll('['+attr+']')){
     const v=e.getAttribute(attr);
     if(!ok.includes(v))badVal.push(attr+'="'+v+'" on '+e.tagName+'.'+(e.className||'').toString().slice(0,24)+' "'+name(e).slice(0,30)+'"');
   }}
 // aria-expanded/pressed/selected on elements where state is meaningless
 for(const e of scope.querySelectorAll('[aria-selected]')){
   if(!vis(e))continue;
   const role=e.getAttribute('role');
   if(!['tab','option','row','gridcell','treeitem'].includes(role))
     badVal.push('aria-selected on role='+(role||e.tagName)+' "'+name(e).slice(0,34)+'"');
 }
 add('ariaBadValues',badVal);
 // 3. details/summary structure
 const det=[];
 for(const d of scope.querySelectorAll('details')){
   if(!vis(d))continue;
   const s=d.querySelector(':scope > summary');
   if(!s)det.push('details no summary "'+(d.innerText||'').trim().slice(0,34)+'"');
   else{
     if(d.firstElementChild!==s)det.push('summary not first child "'+s.innerText.trim().slice(0,34)+'"');
     if(!s.innerText.trim()&&!s.getAttribute('aria-label'))det.push('summary empty');
     if(s.querySelector('button,a[href],input,select,textarea,[tabindex]'))
       det.push('interactive inside summary "'+s.innerText.trim().slice(0,34)+'"');
   }}
 add('detailsSummary',det);
 // 4. radio/checkbox groups sharing a name without fieldset/legend or group label
 const groups={};
 for(const e of scope.querySelectorAll('input[type=radio],input[type=checkbox]')){
   if(!vis(e)||!e.name)continue;
   const k=e.type+':'+e.name; (groups[k]=groups[k]||[]).push(e);
 }
 const grp=[];
 for(const [k,els] of Object.entries(groups)){
   if(els.length<2)continue;
   const fs=els[0].closest('fieldset');
   const labelled=fs&&fs.querySelector('legend')?.innerText.trim();
   const roleGrp=els[0].closest('[role=group],[role=radiogroup]');
   const roleNamed=roleGrp&&(roleGrp.getAttribute('aria-label')||roleGrp.getAttribute('aria-labelledby'));
   if(!labelled&&!roleNamed)grp.push(k+' x'+els.length+' no legend/group name, first "'+name(els[0]).slice(0,30)+'"');
 }
 add('ungroupedChoices',grp);
 // 5. select option sanity
 const sel=[];
 for(const s of scope.querySelectorAll('select')){
   if(!vis(s))continue;
   const seen={};
   for(const o of s.options){
     const t=o.text.trim();
     if(seen[t]!==undefined&&seen[t]!==o.value)
       sel.push('dup option text "'+t.slice(0,30)+'" diff values in "'+name(s).slice(0,26)+'"');
     seen[t]=o.value;
     if(o.selected&&o.disabled&&o.value)
       sel.push('selected disabled option "'+t.slice(0,30)+'" in "'+name(s).slice(0,26)+'"');
   }
   for(const g of s.querySelectorAll('optgroup'))
     if(!g.label)sel.push('optgroup no label in "'+name(s).slice(0,26)+'"');
 }
 add('selectSanity',sel);
 // 6. number/date/time/color/file semantics
 const inp=[];
 for(const e of scope.querySelectorAll('input')){
   if(!vis(e))continue;
   const type=(e.getAttribute('type')||'text').toLowerCase();
   if(!['number','date','time','datetime-local','month','week','color','file'].includes(type))continue;
   if(!name(e)&&!e.labels?.length)inp.push(type+' unnamed');
   if(type==='number'){
     if(e.min!==''&&e.max!==''&&Number(e.min)>Number(e.max))
       inp.push('number min>max "'+name(e).slice(0,30)+'" '+e.min+'>'+e.max);
     if(e.step&&e.step!=='any'&&!(Number(e.step)>0))
       inp.push('number bad step "'+name(e).slice(0,30)+'" step='+e.step);
   }
   if(type==='file'&&!e.getAttribute('accept'))
     inp.push('file no accept "'+name(e).slice(0,30)+'"');
 }
 add('specialInputs',inp);
 // 7. pointer-only instruction copy in visible text / title / aria-label
 const ptr=[];
 const ptrRe=/\b(right-click|double-click|hover|click here|click to|click the|click on|drag (to|the|and|it|them|slides|blocks|cards|rows|files))\b/i;
 const twinRe=/arrow|enter|f2|keyboard|tab to|press|shift\+f10|ctrl|alt\+|buttons?\b/i;
 const checkCopy=(t,where)=>{
   if(!t||t.length<8)return;
   if(ptrRe.test(t)&&!twinRe.test(t))ptr.push(where+' "'+t.trim().replace(/\s+/g,' ').slice(0,72)+'"');
 };
 for(const e of scope.querySelectorAll('[title],[aria-label]')){
   if(!vis(e))continue;
   checkCopy(e.getAttribute('title'),'title');
   checkCopy(e.getAttribute('aria-label'),'aria-label');
 }
 const walker=document.createTreeWalker(scope,NodeFilter.SHOW_TEXT);
 let node;
 while(node=walker.nextNode()){
   const t=node.textContent.trim(); if(t.length<8)continue;
   const p=node.parentElement; if(!p||!vis(p))continue;
   if(p.closest('code,pre,kbd,textarea,input,select,option,script,style'))continue;
   checkCopy(t,'text');
 }
 add('pointerOnlyCopy',ptr);
 // 8. copy tone: exclamation buttons, Oops/Sorry, three dots
 const tone=[];
 for(const e of scope.querySelectorAll('button,a,[role=button]')){
   if(!vis(e))continue;
   const t=(e.innerText||'').trim();
   if(t.includes('!'))tone.push('! button "'+t.slice(0,40)+'"');
 }
 const w2=document.createTreeWalker(scope,NodeFilter.SHOW_TEXT);
 while(node=w2.nextNode()){
   const t=node.textContent.trim(); if(t.length<4)continue;
   const p=node.parentElement; if(!p||!vis(p))continue;
   if(p.closest('code,pre,kbd,textarea,input,select,option,script,style'))continue;
   if(/\b(oops|uh oh|whoops)\b/i.test(t))tone.push('oops "'+t.slice(0,56)+'"');
   if(/\.\.\./.test(t))tone.push('three-dots "'+t.slice(0,56)+'"');
 }
 add('copyTone',tone);
 // 9. user-select none on text-bearing leaf elements
 const nosel=[];
 for(const e of scope.querySelectorAll('p,li,td,th,span,div,h2,h3,h4,label')){
   if(!vis(e)||e.children.length)continue;
   const t=(e.innerText||'').trim(); if(t.length<24)continue;
   if(getComputedStyle(e).userSelect==='none')
     nosel.push(e.tagName+'.'+(e.className||'').toString().slice(0,24)+' "'+t.slice(0,44)+'"');
   if(nosel.length>6)break;
 }
 add('textNotSelectable',nosel);
 // 10. icon+text button vertical alignment (icon centre vs button centre)
 const align=[];
 for(const b of scope.querySelectorAll('button,a[role=button]')){
   if(!vis(b))continue;
   const icon=b.querySelector(':scope > i, :scope > svg');
   const t=(b.innerText||'').trim();
   if(!icon||!t)continue;
   const br=b.getBoundingClientRect(), ir=icon.getBoundingClientRect();
   if(!ir.height||ir.height>br.height)continue;
   const off=Math.abs((ir.top+ir.height/2)-(br.top+br.height/2));
   if(off>3.5)align.push('"'+t.slice(0,30)+'" icon off-centre '+off.toFixed(1)+'px btnH'+Math.round(br.height));
 }
 add('iconAlign',align);
 // 11. abbr / time / video / audio / canvas semantics
 const media=[];
 for(const e of scope.querySelectorAll('abbr'))if(vis(e)&&!e.title)media.push('abbr no title "'+e.innerText.trim().slice(0,20)+'"');
 for(const e of scope.querySelectorAll('time'))if(vis(e)&&e.getAttribute('datetime')&&isNaN(Date.parse(e.getAttribute('datetime'))))
   media.push('time bad datetime "'+e.getAttribute('datetime')+'"');
 for(const e of scope.querySelectorAll('video,audio')){
   if(!vis(e))continue;
   if(!e.controls&&!e.getAttribute('aria-label'))media.push(e.tagName+' no controls/label');
   if(e.tagName==='VIDEO'&&!e.querySelector('track[kind=captions],track[kind=subtitles]')&&e.controls)
     media.push('video controls no captions track');
 }
 for(const e of scope.querySelectorAll('canvas')){
   if(!vis(e))continue;
   const labelled=e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')||e.getAttribute('role');
   if(!labelled&&!e.innerText.trim())media.push('canvas no label/fallback .'+(e.className||'').toString().slice(0,26));
 }
 add('mediaSemantics',media);
 // 12. aria-busy stuck / loading spinner names
 const busy=[];
 for(const e of scope.querySelectorAll('[aria-busy="true"]'))
   if(vis(e))busy.push('aria-busy true "'+name(e).slice(0,34)+'" .'+(e.className||'').toString().slice(0,24));
 for(const e of scope.querySelectorAll('[role=status],[role=alert],[role=progressbar]'))
   if(vis(e)&&!name(e)&&!(e.innerText||'').trim())
     busy.push(e.getAttribute('role')+' empty/unnamed .'+(e.className||'').toString().slice(0,24));
 add('busyLoading',busy);
 // 13. accesskey duplicates (document)
 const ak={},akDup=[];
 for(const e of document.querySelectorAll('[accesskey]')){
   const k=e.getAttribute('accesskey');
   if(ak[k])akDup.push(k); ak[k]=1;
 }
 add('accesskeyDup',akDup);
 return out;
}"""

# NOTE: programmatic focus does not match :focus-visible, so this
# audit false-positives; probe_fix41b Tab-walk is the focus evidence.
FOCUS_AUDIT = r"""() => {
 // Programmatic focus: does a visible indicator appear? Compare
 // outline/box-shadow/border before vs after focus for focusables.
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('[inert],.sr-only');}catch(e){return false;}};
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const els=[...scope.querySelectorAll('button,a[href],input,select,textarea,[tabindex]')]
   .filter(e=>vis(e)&&!e.disabled&&e.tabIndex>=0).slice(0,40);
 const bad=[];
 const sig=e=>{const s=getComputedStyle(e);
   return [s.outlineStyle,s.outlineWidth,s.outlineColor,s.boxShadow,
           s.borderTopColor,s.borderTopWidth,s.backgroundColor].join('|');};
 for(const e of els){
   const before=sig(e);
   e.focus({preventScroll:true});
   const after=sig(e);
   const s=getComputedStyle(e);
   const hasOutline=s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>0;
   if(!hasOutline&&before===after)
     bad.push(e.tagName+'.'+(e.className||'').toString().slice(0,26)
       +' "'+(e.getAttribute('aria-label')||e.innerText||e.placeholder||'').trim().replace(/\s+/g,' ').slice(0,34)+'"');
   e.blur();
 }
 return bad.slice(0,12);
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix41scr", "password": "Probe-Test-Password-123"})
    only = os.environ.get("F41_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    widths = [int(w) for w in os.environ.get("F41_W", "1440,390").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w in widths:
            c = browser.new_context(viewport={"width": w, "height": 900},
                                    has_touch=w < 500, is_mobile=w < 500,
                                    service_workers="block")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, user="fix41scr")
            r = p.evaluate(AUDIT)
            print(f"\n### W={w} chat {json.dumps(r)}", flush=True)
            for tool in tools:
                try:
                    if open_tool(p, tool):
                        r = p.evaluate(AUDIT)
                        keep = {k: v for k, v in r.items() if v}
                        print(f"== {w} {tool} {json.dumps(keep)}", flush=True)
                except Exception as e:
                    print("err", w, tool, str(e)[:160], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
