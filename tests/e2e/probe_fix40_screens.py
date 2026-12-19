"""FIX40-C probe: landmarks/headings, table scope, generic links,
clickable non-buttons, svg/img naming, dialog names, required marks,
autocomplete/type semantics, visible junk/snake_case, aria-hidden
focusables, role values, list semantics, new-tab warnings, doc title.
Run: TMPDIR=/dev/shm/s40c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix40_screens.py
Env: F40_ONLY=tool,tool F40_W=390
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
 const out={title:document.title};
 const add=(k,v)=>{if(v.length)out[k]=[...new Set(v)].slice(0,10);};
 // headings: empty, multiple h1 in scope, vague
 const heads=[...scope.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis);
 add('emptyHeading',heads.filter(h=>!h.innerText.trim()).map(h=>h.tagName+'.'+h.className));
 if(heads.filter(h=>h.tagName==='H1').length>1)
   out.multiH1=heads.filter(h=>h.tagName==='H1').map(h=>h.innerText.trim().slice(0,40));
 // landmarks in whole doc: duplicate unlabeled nav/aside/section[aria-label-less w/ role]
 const lm=[];
 for(const sel of ['nav','aside','[role=navigation]','[role=complementary]','main','[role=main]']){
   const els=[...document.querySelectorAll(sel)].filter(vis);
   const unl=els.filter(e=>!e.getAttribute('aria-label')&&!e.getAttribute('aria-labelledby'));
   if(els.length>1&&unl.length)lm.push(sel+' x'+els.length+' unlabeled '+unl.length);
   if((sel==='main'||sel==='[role=main]')&&els.length!==1)lm.push(sel+' count '+els.length);}
 add('landmarks',lm);
 // tables: th scope, caption/name
 const tbl=[];
 for(const t of scope.querySelectorAll('table')){ if(!vis(t))continue;
   const ths=[...t.querySelectorAll('th')];
   const noscope=ths.filter(th=>!th.getAttribute('scope')&&!th.id);
   if(ths.length&&noscope.length)tbl.push('th no scope '+noscope.length+'/'+ths.length+' first:"'+ths[0].innerText.trim().slice(0,24)+'"');
   if(!t.querySelector('caption')&&!t.getAttribute('aria-label')&&!t.getAttribute('aria-labelledby'))
     tbl.push('table no caption/name rows='+t.rows.length+' firstcell:"'+(t.rows[0]?.innerText||'').trim().slice(0,30)+'"');}
 add('tables',tbl);
 // generic links + href junk + new tab warning
 const lnk=[];
 for(const a of scope.querySelectorAll('a')){ if(!vis(a))continue;
   const t=name(a).toLowerCase();
   if(/^(here|click here|more|read more|link|open|view|details|this|go|see more)$/.test(t))
     lnk.push('generic "'+t+'" href='+(a.getAttribute('href')||'').slice(0,40));
   const href=a.getAttribute('href')||'';
   if(href==='#'||href.startsWith('javascript:'))lnk.push('junk href "'+name(a).slice(0,30)+'" '+href.slice(0,30));
   if(a.target==='_blank'&&!/new tab|new window/i.test(name(a)+' '+(a.title||'')))
     lnk.push('blank no warn "'+name(a).slice(0,36)+'"');}
 add('links',lnk);
 // clickable non-interactive: onclick attr or cursor pointer + no role/tabindex
 const clk=[];
 for(const e of scope.querySelectorAll('div,span,li,td,tr,p,img,section,article')){
   if(!vis(e))continue;
   const hasClick=e.hasAttribute('onclick');
   if(hasClick&&!e.getAttribute('role')&&e.tabIndex<0)
     clk.push(e.tagName+'.'+(e.className||'').toString().slice(0,30)+' "'+name(e).slice(0,30)+'" onclick');}
 add('clickableNonButton',clk);
 // role=button/link/menuitem/tab/switch/checkbox without tabindex or aria state
 const roleBad=[];
 for(const e of scope.querySelectorAll('[role=button],[role=link],[role=menuitem],[role=switch],[role=checkbox],[role=radio]')){
   if(!vis(e))continue;
   if(e.tabIndex<0&&!['BUTTON','A','INPUT'].includes(e.tagName))
     roleBad.push(e.getAttribute('role')+' not focusable "'+name(e).slice(0,30)+'"');
   if(['switch','checkbox','radio'].includes(e.getAttribute('role'))
      &&e.tagName!=='INPUT'&&!e.hasAttribute('aria-checked'))
     roleBad.push(e.getAttribute('role')+' no aria-checked "'+name(e).slice(0,30)+'"');}
 add('roleBad',roleBad);
 // aria-hidden containing focusable (visible)
 const ah=[];
 for(const e of document.querySelectorAll('[aria-hidden="true"]')){
   for(const f of e.querySelectorAll('button,a[href],input,select,textarea,[tabindex]')){
     if(f.tabIndex>=0&&vis(f)&&!f.disabled)ah.push('"'+name(f).slice(0,30)+'" in aria-hidden .'+(e.className||'').toString().slice(0,26));}}
 add('ariaHiddenFocusable',ah);
 // svg naming: visible svg not aria-hidden, no title/label; inside named button = noise?
 const svg=[];
 for(const e of scope.querySelectorAll('svg')){ if(!vis(e))continue;
   if(e.getAttribute('aria-hidden')==='true')continue;
   const labelled=e.getAttribute('aria-label')||e.querySelector('title');
   if(!labelled)svg.push('svg no hide/label .'+(e.getAttribute('class')||'').slice(0,30)
     +' in '+(e.closest('button,a')?'"'+name(e.closest('button,a')).slice(0,26)+'"':e.parentElement.tagName+'.'+(e.parentElement.className||'').toString().slice(0,24)));}
 add('svg',svg);
 // img alt quality
 const img=[];
 for(const e of scope.querySelectorAll('img')){ if(!vis(e))continue;
   if(!e.hasAttribute('alt'))img.push('no alt src='+(e.getAttribute('src')||'').slice(-40));
   else if(/\.(png|jpe?g|gif|webp|svg)$/i.test(e.alt.trim())||/^(image|picture|photo|img) of\b/i.test(e.alt.trim()))
     img.push('bad alt "'+e.alt.slice(0,40)+'"');}
 add('imgAlt',img);
 // dialogs / role dialog/alertdialog/menu/listbox/tree/grid names
 const dlg=[];
 for(const e of scope.querySelectorAll('dialog,[role=dialog],[role=alertdialog],[role=menu],[role=listbox],[role=tree],[role=grid],[role=tablist]')){
   if(!vis(e))continue;
   if(!e.getAttribute('aria-label')&&!e.getAttribute('aria-labelledby'))
     dlg.push((e.getAttribute('role')||e.tagName)+' no name .'+(e.className||'').toString().slice(0,30)
       +' "'+(e.innerText||'').trim().slice(0,30)+'"');}
 add('unnamedContainers',dlg);
 // required indication + autocomplete/type semantics
 const req=[],sem=[];
 for(const e of scope.querySelectorAll('input,select,textarea')){ if(!vis(e))continue;
   const type=(e.getAttribute('type')||'text').toLowerCase();
   if(['hidden','checkbox','radio','file','range','color','button','submit'].includes(type))continue;
   const lab=(e.labels?.length?[...e.labels].map(l=>l.innerText).join(' '):'')
     +' '+(e.getAttribute('aria-label')||'')+' '+(e.placeholder||'');
   if(e.required&&!/\*|required/i.test(lab))req.push('required unmarked "'+name(e).slice(0,36)+'"');
   if(!e.required&&/\*\s*$/.test(lab.trim())&&e.getAttribute('aria-required')!=='true')
     req.push('star but not required "'+name(e).slice(0,36)+'"');
   const hint=(lab+' '+(e.name||'')+' '+(e.id||'')).toLowerCase();
   if(type==='text'&&/e-?mail/.test(hint))sem.push('email as text "'+name(e).slice(0,30)+'"');
   if(type==='text'&&/\b(phone|mobile|telephone)\b/.test(hint))sem.push('phone as text "'+name(e).slice(0,30)+'"');
   if(type==='text'&&/\b(website|url|link address)\b/.test(hint)&&!/search/.test(hint))sem.push('url as text "'+name(e).slice(0,30)+'"');
   if((type==='email'||type==='password')&&!e.getAttribute('autocomplete'))
     sem.push(type+' no autocomplete "'+name(e).slice(0,30)+'"');
   if(type==='search'&&!name(e)&&!e.placeholder)sem.push('search unnamed');
   if(e.maxLength>0&&e.maxLength<100000&&!e.getAttribute('aria-describedby')&&e.value.length>=e.maxLength)
     sem.push('maxlength hit silent "'+name(e).slice(0,30)+'"');}
 add('requiredMarks',req); add('fieldSemantics',sem);
 // range/slider/progress values
 const val=[];
 for(const e of scope.querySelectorAll('input[type=range],[role=slider],[role=progressbar],[role=meter]')){
   if(!vis(e))continue;
   if(!name(e))val.push(e.tagName+'/'+(e.getAttribute('role')||e.type)+' unnamed');
   if(e.getAttribute('role')&&!e.hasAttribute('aria-valuenow')&&e.tagName!=='INPUT')
     val.push(e.getAttribute('role')+' no valuenow "'+name(e).slice(0,26)+'"');}
 add('valueControls',val);
 // list semantics
 const lst=[];
 for(const e of scope.querySelectorAll('ul,ol')){ if(!vis(e))continue;
   for(const c of e.children) if(!['LI','SCRIPT','TEMPLATE'].includes(c.tagName))
     lst.push(e.tagName+' child '+c.tagName+'.'+(c.className||'').toString().slice(0,24));}
 add('listSemantics',lst);
 // visible junk / snake_case / jargon in text nodes (leaf-ish)
 const junk=[],snake=[];
 const walker=document.createTreeWalker(scope,NodeFilter.SHOW_TEXT);
 let node; const seen=new Set();
 while(node=walker.nextNode()){
   const t=node.textContent.trim(); if(!t||t.length<2)continue;
   const p=node.parentElement; if(!p||!vis(p))continue;
   if(p.closest('code,pre,kbd,samp,textarea,input,select,option'))continue;
   if(/\b(undefined|NaN|\[object Object\]|null)\b/.test(t)&&!seen.has(t)){seen.add(t);junk.push('"'+t.slice(0,60)+'"');}
   const m=t.match(/\b[a-z]+(?:_[a-z0-9]+){1,}\b/g);
   if(m)for(const s of m)if(!seen.has(s)){seen.add(s);snake.push(s+' in "'+t.slice(0,44)+'"');}
 }
 add('visibleJunk',junk); add('snakeCaseVisible',snake);
 // buttons with only punctuation/emoji-ish or ALL CAPS long
 const btn=[];
 for(const e of scope.querySelectorAll('button')){ if(!vis(e))continue;
   const t=(e.innerText||'').trim();
   if(t&&t.length>12&&t===t.toUpperCase()&&/[A-Z]{4}/.test(t))btn.push('caps "'+t.slice(0,40)+'"');}
 add('capsButtons',btn);
 return out;
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix40scr", "password": "Probe-Test-Password-123"})
    only = os.environ.get("F40_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    widths = [int(w) for w in os.environ.get("F40_W", "390").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w in widths:
            c = browser.new_context(viewport={"width": w, "height": 844},
                                    has_touch=w < 500, is_mobile=w < 500,
                                    service_workers="block")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, user="fix40scr")
            print(f"\n### W={w} chat {json.dumps(p.evaluate(AUDIT))}")
            for tool in tools:
                try:
                    if open_tool(p, tool):
                        r = p.evaluate(AUDIT)
                        keep = {k: v for k, v in r.items() if v}
                        print(f"== {w} {tool} {json.dumps(keep)}")
                except Exception as e:
                    print("err", w, tool, str(e)[:160])
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
